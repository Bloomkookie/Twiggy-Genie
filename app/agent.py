"""Genie calls the actual remote-style MCP endpoint, not a private commerce shortcut.

An optional LLM extracts intent; deterministic code owns selection, constraints
and consent. With no key, a local language parser supports common requests.
"""
import os,re,json
from contextlib import asynccontextmanager
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from . import store
from .models import normalize_allergens
MCP_URL=os.getenv("MCP_INTERNAL_URL","http://127.0.0.1:8000/mcp")
YES={"yes","confirm","yes please","place order","yes order it","haan","ha","han","confirm order"}
NO={"no","no thanks","cancel","not now","nahi"}
CUISINES={"chinese":"Chinese","south indian":"South Indian","north indian":"North Indian","street food":"Street Food","dessert":"Desserts","sweet":"Desserts","seafood":"Seafood","healthy":"Healthy","biryani":"Biryani"}
ALLERGENS={"peanuts":"peanut","peanut":"peanut","dairy":"dairy","milk":"dairy","gluten":"gluten","soy":"soy","shellfish":"shellfish","tree nuts":"tree_nut","nuts":"tree_nut","egg":"egg"}
def parse(text):
    t=text.lower().strip()
    q={"allergens":[],"quantity":1}
    for word,a in ALLERGENS.items():
        if re.search(r"(?:no|without|allergic to|avoid|free of)\s+"+re.escape(word)+r"\b|\b"+re.escape(word)+r"[ -]free",t):q["allergens"].append(a)
    if "jain" in t:q["diet"]="jain"
    elif re.search(r"\bvegetarian\b|\bveg\b",t) and "nonveg" not in t and "non-veg" not in t:q["diet"]="veg"
    m=re.search(r"(?:under|below|within|max(?:imum)?|budget(?: of)?|up to)\s*(?:₹|rs\.?\s*)?(\d[\d,]*)",t)
    if m:q["max_price"]=int(m.group(1).replace(",",""))
    m=re.search(r"(\d+)\s*(?:minutes?|mins?)",t)
    if m:q["max_eta"]=int(m.group(1))
    if "less spicy" in t or "mild" in t or "not spicy" in t:q["spice_max"]=2
    elif "spicy" in t or "teekha" in t:q["spice_min"]=4
    for word,cuisine in CUISINES.items():
        if word in t:q["cuisine"]=cuisine;break
    for dish in ("chicken biryani","paneer biryani","prawn curry","egg fried rice","paneer tikka","masala dosa","fried rice","butter chicken","chole","pizza","idli","samosa","paneer","dosa","biryani","rice","dal"):
        if dish in t:q["query"]=dish;break
    m=re.search(r"\b(?:order|get me|add|need|want)\s+(\d+)\b",t)
    if m:q["quantity"]=min(100,int(m.group(1)));q["explicit_quantity"]=True
    elif "for two" in t:q["quantity"]=2;q["explicit_quantity"]=True
    elif "for three" in t:q["quantity"]=3;q["explicit_quantity"]=True
    m=re.search(r"\bfrom\s+(.+?)(?:,|\bwhatever\b|$)",text,re.I)
    if m:q["restaurant_name"]=m.group(1).strip()
    q["allergens"]=normalize_allergens(q["allergens"])
    return q
async def interpret(text,context):
    parsed=parse(text)
    key=os.getenv("LLM_API_KEY")
    if not key:return parsed,0,False
    prompt="""Extract food search intent as JSON, without actions or commentary. Keys only: query (dish name), cuisine (one of South Indian, North Indian, Chinese, Street Food, Healthy, Seafood, Biryani, Desserts), diet (veg/jain/eggetarian/nonveg), max_price (total INR), max_eta (minutes), spice_min, spice_max (0–5), allergens (additional exclusions), quantity, restaurant_name. Omit uncertain values. Do not invent missing limits. Return a JSON object."""
    try:
        async with httpx.AsyncClient(timeout=20) as http:
            r=await http.post(os.getenv("LLM_BASE_URL","https://generativelanguage.googleapis.com/v1beta/openai").rstrip("/")+"/chat/completions",headers={"Authorization":"Bearer "+key},json={"model":os.getenv("LLM_MODEL","gemini-2.5-flash"),"messages":[{"role":"system","content":prompt},{"role":"user","content":text}],"response_format":{"type":"json_object"}})
            r.raise_for_status(); j=r.json(); raw=json.loads(j["choices"][0]["message"]["content"])
        # Local explicit controls take precedence. LLM cannot place orders or authorize overrides.
        allowed={"query","cuisine","diet","max_price","max_eta","spice_min","spice_max","allergens","quantity","restaurant_name"}
        merged={k:v for k,v in raw.items() if k in allowed}
        for k,v in parsed.items():
            if k=="allergens":merged[k]=normalize_allergens(list(merged.get(k,[]))+v)
            elif k=="quantity" and v==1 and not parsed.get("explicit_quantity"):continue
            else:merged[k]=v
        return merged,j.get("usage",{}).get("total_tokens",0),True
    except Exception:return parsed,0,False
@asynccontextmanager
async def connect(token):
    async with streamablehttp_client(MCP_URL,headers={"Authorization":"Bearer "+token}) as (read,write,_):
        async with ClientSession(read,write) as session:
            await session.initialize()
            yield session
class ToolFailure(Exception):pass
async def call(session,name,args):
    r=await session.call_tool(name,args)
    if r.isError:raise ToolFailure(" ".join(getattr(c,"text","") for c in r.content))
    return r.structuredContent if r.structuredContent is not None else json.loads(r.content[0].text)
def event(kind,**kwargs):return {"type":kind,**kwargs}
async def chat(uid,token,text):
    pending,ctx=store.convo(uid)
    lower=text.lower().strip().rstrip(".!")
    profile=store.get_profile(uid)
    tokens=0;used_llm=False
    try:
      async with connect(token) as session:
        if lower in YES:
            if not pending:
                yield event("reply",text="There is no active preview to confirm. What would you like to order?",outcome="clarify");return
            yield event("tool",name="place_order",detail="Checking the saved preview and confirmation")
            result=await call(session,"place_order",{"confirmation_id":pending})
            if result["requires_extra_confirmation"]:
                store.save_convo(uid,result["confirmation_id"],ctx)
                yield event("reply",text=result["message"]+" Reply yes again to proceed.",outcome="reconfirm");return
            store.save_convo(uid,None,{"last_order":result["order"]["order_id"]})
            yield event("order",order=result["order"])
            yield event("reply",text="Order placed! I'll keep you updated.",outcome="placed");return
        if lower in NO:
            store.save_convo(uid,None,ctx)
            yield event("reply",text="Okay, I won't place the order. Your cart is still saved.",outcome="declined");return
        if "track" in lower or "where is my order" in lower or "cancel order" in lower:
            m=re.search(r"TG-[A-Fa-f0-9]+",text); oid=m.group(0).upper() if m else ctx.get("last_order")
            if not oid:yield event("reply",text="Which order ID should I check?",outcome="clarify");return
            name="cancel_order" if "cancel" in lower else "track_order"
            yield event("tool",name=name,detail="Checking your order")
            order=await call(session,name,{"order_id":oid});yield event("order",order=order)
            yield event("reply",text=f"Order {oid}: {order['status'].replace('_',' ').title()}.",outcome="tracking");return
        # Every other user message revokes conversational approval.
        store.save_convo(uid,None,ctx)
        yield event("tool",name="view_cart",detail="Reading your current cart")
        cart=await call(session,"view_cart",{})
        edit=re.search(r"(?:make it|change (?:it|quantity) to|set quantity to)\s+(one|two|three|four|five|\d+)",lower)
        is_swap="swap" in lower or "less spicy" in lower and bool(cart["items"])
        if edit:
            if len(cart["items"])!=1:
                yield event("reply",text="Which dish would you like me to change the quantity of?",outcome="clarify");return
            n={"one":1,"two":2,"three":3,"four":4,"five":5}.get(edit.group(1),int(edit.group(1)) if edit.group(1).isdigit() else 1)
            item=cart["items"][0]
            limit=ctx.get("max_price",profile.budget)
            if item["price"]*n>limit:
                yield event("reply",text=f"That would cost ₹{item['price']*n}, above your ₹{limit} limit. What budget would you like to use?",outcome="clarify");return
            yield event("tool",name="edit_cart",detail=f"Setting {item['name']} quantity to {n}")
            cart=await call(session,"edit_cart",{"dish_id":item["id"],"quantity":n})
        else:
            q,tokens,used_llm=await interpret(text,ctx)
            yield event("usage",tokens=tokens,llm=used_llm)
            if not any(q.get(k) is not None for k in ("query","cuisine","diet","max_price","max_eta","spice_min","spice_max","restaurant_name")) and not q.get("allergens") and not any(w in lower for w in ("lunch","dinner","breakfast","vegetarian")):
                yield event("reply",text="What are you in the mood for — a cuisine, a dish, or a budget?",outcome="clarify");return
            quantity=int(q.get("quantity",1))
            extra=q.get("allergens",[])
            # Explicit requests for an allergenic category cannot silently become another dish.
            if ("egg" in lower and "egg" in profile.allergens) or (any(w in lower for w in ("prawn","shrimp","shellfish")) and "shellfish" in profile.allergens):
                yield event("reply",text="That request conflicts with your saved allergy. Would you like a compatible alternative?",outcome="refused");return
            if is_swap:
                if len(cart["items"])!=1:yield event("reply",text="Which dish should I swap?",outcome="clarify");return
                item=cart["items"][0];quantity=item["quantity"]
                q.pop("query",None);q["spice_max"]=min(2,max(0,item["spice_level"]-1))
                for k in ("max_price","diet","allergens","max_eta"):
                    if k not in q and k in ctx:q[k]=ctx[k]
            limit=q.get("max_price",profile.budget)
            if q.get("max_price") is None and q.get("explicit_quantity") and quantity>=5:
                # Explicit bulk quantity: proposal may exceed the default; requires double consent.
                limit=100000
            args={k:v for k,v in q.items() if k in ("query","cuisine","diet","max_eta","spice_min","spice_max","allergens","restaurant_name") and v is not None}
            args.update(max_price=max(0,limit-(0 if is_swap else cart["total"])),quantity=quantity,limit=30)
            yield event("tool",name="search_restaurants",detail="Finding open restaurants and compatible dishes")
            search=await call(session,"search_restaurants",args)
            if not search["restaurants"]:
                yield event("reply",text="I couldn't find an exact match that meets your constraints. Would you like to try another dish or change a non-safety preference?",outcome="refused");return
            candidates=[d for r in search["restaurants"] for d in r["matching_dishes"]]
            selected=sorted(candidates,key=lambda d:(-d["rating"],d["eta_minutes"],d["price"],d["id"]))[0]
            yield event("tool",name="get_menu",detail="Checking the selected restaurant's menu")
            menu=await call(session,"get_menu",{"restaurant_id":selected["restaurant_id"]})
            if selected["id"] not in {d["id"] for d in menu["dishes"]}:raise ToolFailure("Selected menu item unavailable")
            total=selected["price"]*quantity+(0 if is_swap else cart["total"])
            if total>limit:raise ToolFailure("Budget exceeded")
            name="edit_cart" if is_swap else "add_to_cart"
            add={"dish_id":selected["id"],"quantity":quantity}
            if is_swap:add["remove_dish_id"]=item["id"]
            if total>profile.budget:add["budget_override"]=total
            yield event("tool",name=name,detail=f"{quantity} × {selected['name']}")
            cart=await call(session,name,add)
            ctx={**ctx,**{k:v for k,v in q.items() if k in ("max_price","diet","allergens","max_eta")}}
        yield event("cart",cart=cart)
        yield event("tool",name="preview_order",detail="Creating an expiring confirmation for this exact cart")
        preview=await call(session,"preview_order",{})
        store.save_convo(uid,preview["confirmation_id"],ctx)
        label=", ".join(f"{i['quantity']} × {i['name']}" for i in cart["items"])
        note=" This exceeds your default budget or ₹2,000, so I'll ask you to confirm twice." if preview["requires_extra_confirmation"] else ""
        yield event("reply",text=f"Here's your cart: {label}. Total ₹{cart['total']}, estimated delivery {cart['eta_minutes']} min. {note} Reply yes to confirm or tell me what to change.",outcome="preview")
    except (ToolFailure,ValueError) as exc:
        yield event("reply",text=f"I couldn't complete that safely: {str(exc)[:250]}. Please change your request or preview again.",outcome="refused")
    except Exception:
        yield event("reply",text="Genie couldn't connect to the ordering service. Please try again.",outcome="error")
