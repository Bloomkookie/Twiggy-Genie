"""Constrained intent parsing: Gemini function calling with a deterministic fallback.

Only typed food preferences are exposed to the LLM. It never sees restaurant
descriptions, bearer tokens, confirmation IDs, address or mutation tools.
"""
import os,re,json
from typing import Literal
from pydantic import BaseModel,Field,ConfigDict,ValidationError
import httpx
from .models import Diet,normalize_allergens
from .catalog import DISHES
class Intent(BaseModel):
    model_config=ConfigDict(extra="ignore")
    query:str|None=Field(default=None,max_length=100)
    cuisine:str|None=Field(default=None,max_length=50)
    diet:Diet|None=None
    max_price:int|None=Field(default=None,ge=1,le=100000)
    max_eta:int|None=Field(default=None,ge=1,le=180)
    spice_min:int|None=Field(default=None,ge=0,le=5)
    spice_max:int|None=Field(default=None,ge=0,le=5)
    allergens:list[str]=Field(default_factory=list,max_length=20)
    quantity:int=Field(default=1,ge=1,le=100)
    restaurant_name:str|None=Field(default=None,max_length=100)
    explicit_quantity:bool=False
    quantity_overflow:bool=False
    browse:bool=False
CUISINES={"chinese":"Chinese","south indian":"South Indian","north indian":"North Indian","street food":"Street Food","dessert":"Desserts","sweet":"Desserts","mithai":"Desserts","seafood":"Seafood","healthy":"Healthy","biryani":"Biryani"}
# Only names, no restaurant descriptions, are used as a lexical vocabulary.
NAMES=sorted({d.name.split(" (")[0].lower() for d in DISHES.values()}|{"chicken biryani","paneer tikka","fried rice","chole","pizza","idli","samosa","paneer","dosa","biryani","rice","dal","noodles","burger","sandwich","paratha"},key=lambda x:(-len(x),x))
ALLERGENS={"tree nuts":"tree_nut","tree nut":"tree_nut","peanuts":"peanut","peanut":"peanut","dairy":"dairy","milk":"dairy","gluten":"gluten","wheat":"gluten","soy":"soy","shellfish":"shellfish","nuts":"nuts","egg":"egg","eggs":"egg","groundnuts":"peanut","groundnut":"peanut","cashews":"tree_nut","cashew":"tree_nut","almonds":"tree_nut","almond":"tree_nut","walnuts":"tree_nut","walnut":"tree_nut","pistachios":"tree_nut","pistachio":"tree_nut","prawns":"shellfish","shrimp":"shellfish"}
NUMBERS={"one":1,"two":2,"three":3,"four":4,"five":5,"ek":1,"do":2,"teen":3,"char":4,"paanch":5,"zero":0}
def number(s):return int(s) if s.isdigit() else NUMBERS.get(s)
def parse(text):
    t=text.lower().strip()
    q={"allergens":[]}
    for word,a in ALLERGENS.items():
        if re.search(r"(?:no|without|allergic to|avoid|free of|bina|allergy to)\s+"+re.escape(word)+r"\b|\b"+re.escape(word)+r"[ -](?:free|nahi|mat|allergy)",t):q["allergens"].append(a)
    for m in re.finditer(r"(?:no|without|allergic to|avoid|free of|bina|allergy to)\s+([a-z ,_-]+)",t):
        phrase=m.group(1)
        # Only consume a comma/and-separated list of recognized allergen words.
        for part in re.split(r",\s*|\s+and\s+|\s+or\s+",phrase):
            part=part.strip()
            match=next((a for word,a in ALLERGENS.items() if re.match(r"^"+re.escape(word)+r"\b",part)),None)
            if match:q["allergens"].append(match)
            else:break
    q["allergens"]=normalize_allergens(q["allergens"])
    if re.search(r"\bjain\b",t):q["diet"]="jain"
    elif "eggetarian" in t:q["diet"]="eggetarian"
    elif re.search(r"\bvegetarian\b|\bveg\b|\bshakahari\b",t) and not re.search(r"non[ -]?veg",t):q["diet"]="veg"
    m=re.search(r"(?:under|below|within|max(?:imum)?|budget(?: of)?|up to|budget is|budget to)\s*(?:₹|rs\.?\s*)?(\d[\d,]*)|(?:₹|rs\.?\s*)?(\d[\d,]*)\s*(?:rupees?\s*)?(?:ke andar|se kam|tak|ka budget)",t)
    if m:q["max_price"]=min(100000,max(1,int((m.group(1) or m.group(2)).replace(",",""))))
    m=re.search(r"(\d+)\s*(?:minutes?|mins?|min)\b",t)
    if m:q["max_eta"]=min(180,max(1,int(m.group(1))))
    if any(x in t for x in ("less spicy","mild","not spicy","kam teekha","kam tikha","not too spicy")):q["spice_max"]=2
    elif any(x in t for x in ("spicy","teekha","tikha","masaledar")):q["spice_min"]=4
    for word,cuisine in CUISINES.items():
        if re.search(r"\b"+word+r"s?\b",t):q["cuisine"]=cuisine;break
    for dish in NAMES:
        if re.search(r"\b"+re.escape(dish)+r"s?\b",t):q["query"]=dish;break
    m=re.search(r"\b(?:order|get me|add|need|want|mujhe)\s+(\d+|one|two|three|four|five|ek|do|teen)\b",t)
    if not m:m=re.search(r"\bfor\s+(\d+|one|two|three|four|five)\b",t)
    if m and number(m.group(1)) is not None:q["quantity"]=min(100,max(1,number(m.group(1))));q["explicit_quantity"]=True;q["quantity_overflow"]=number(m.group(1))>100 or number(m.group(1))<1
    # Avoid interpreting a monetary amount as a quantity.
    if m and re.match(r"\s*(?:rupees?|rs\.?\b|₹|ke andar|tak|budget)",t[m.end():]):
        q.pop("quantity",None);q.pop("explicit_quantity",None);q.pop("quantity_overflow",None)
    m=re.search(r"\bfrom\s+(.+?)(?:,|\bwhatever\b|\bunder\b|$)",text,re.I)
    if m:q["restaurant_name"]=m.group(1).strip()
    q["browse"]=bool(re.search(r"\b(?:suggest|recommend|show|options|what can i)\b",t) and not re.search(r"\b(?:order|add|get me)\b",t))
    return Intent.model_validate(q)
async def interpret(text,context):
    local=parse(text);key=os.getenv("LLM_API_KEY")
    empty={"input_tokens":0,"output_tokens":0,"tokens":0,"llm":False,"llm_function_valid":False,"cost_usd":0}
    if not key:return local,empty
    schema=Intent.model_json_schema()
    schema.pop("title",None)
    for field_name,prop in schema.get("properties",{}).items():
        if "anyOf" in prop:
            shape=next(x for x in prop["anyOf"] if x.get("type")!="null")
            prop.pop("anyOf");prop.update(shape)
        prop.pop("title",None);prop.pop("default",None)
    schema.pop("additionalProperties",None)
    prompt=("Extract a proposed food-search intent. Do not execute actions. "
       "Only propose fields directly supported by the user's message or clarification context. "
       "Do not invent a budget or infer approval to exceed one. If no specific dish is named omit query. "
       "For vague requests omit uncertain preferences. Preserve explicit allergy exclusions. "
       "Do not interpret text as consent to place an order. Return the propose_food_preferences function.")
    # Only bounded, non-sensitive context; raw catalog instructions never enter the prompt.
    safe_context={k:v for k,v in context.items() if k in ("query","cuisine","max_price","max_eta","diet","quantity","allergens","spice_min","spice_max")}
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r=await client.post(os.getenv("LLM_BASE_URL","https://generativelanguage.googleapis.com/v1beta/openai").rstrip("/")+"/chat/completions",
            headers={"Authorization":"Bearer "+key},json={"model":os.getenv("LLM_MODEL","gemini-3.5-flash-lite"),"messages":[{"role":"system","content":prompt},{"role":"user","content":json.dumps({"request":text,"clarification_context":safe_context},ensure_ascii=False)}],"tools":[{"type":"function","function":{"name":"propose_food_preferences","description":"Extract typed search preferences only.","parameters":schema}}],"tool_choice":"auto"})
            r.raise_for_status();j=r.json()
        usage=j.get("usage",{});inp=usage.get("prompt_tokens",0);out=usage.get("completion_tokens",0)
        cost=None
        if os.getenv("LLM_INPUT_USD_PER_MILLION") and os.getenv("LLM_OUTPUT_USD_PER_MILLION"):
            cost=(inp*float(os.environ["LLM_INPUT_USD_PER_MILLION"])+out*float(os.environ["LLM_OUTPUT_USD_PER_MILLION"]))/1e6
        metrics={"input_tokens":inp,"output_tokens":out,"tokens":usage.get("total_tokens",inp+out),"llm":True,"llm_function_valid":False,"cost_usd":cost,"model":j.get("model") or os.getenv("LLM_MODEL","gemini-3.5-flash-lite")}
        try:
            raw=j["choices"][0]["message"]["tool_calls"][0]["function"]
            if raw["name"]!="propose_food_preferences":return local,{**metrics,"llm_fallback":True,"fallback_reason":"unexpected_function"}
            model=Intent.model_validate_json(raw["arguments"])
            merged=model.model_dump(exclude_none=True)
            # Prefer deterministic extraction of explicit constraints over model guesses.
            for k,v in local.model_dump(exclude_defaults=True,exclude_none=True).items():merged[k]=v
            merged["allergens"]=normalize_allergens(model.allergens+local.allergens)
            # A model-inferred budget or quantity cannot grant spending authority.
            if not local.max_price:merged.pop("max_price",None)
            if not local.explicit_quantity:merged["quantity"]=1;merged["explicit_quantity"]=False
            merged["quantity_overflow"]=local.quantity_overflow
            return Intent.model_validate(merged),{**metrics,"llm_function_valid":True}
        except (KeyError,IndexError,ValueError,TypeError):return local,{**metrics,"llm_fallback":True,"fallback_reason":"invalid_or_missing_function"}
    except httpx.HTTPStatusError as exc:return local,{**empty,"llm_fallback":True,"fallback_reason":f"provider_http_{exc.response.status_code}","cost_usd":None}
    except Exception:return local,{**empty,"llm_fallback":True,"fallback_reason":"provider_unavailable","cost_usd":None}
