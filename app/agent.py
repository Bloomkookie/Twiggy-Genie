"""Genie: typed intent -> safe MCP search -> proposal -> explicit consent.
All mutations and order confirmation use the authenticated official MCP client.
"""
import os,re,json,asyncio,weakref
from contextlib import asynccontextmanager
from datetime import datetime
from zoneinfo import ZoneInfo
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from . import store,commerce
from .intent import interpret,parse,number
from .models import normalize_allergens
MCP_URL=os.getenv("MCP_INTERNAL_URL",f"http://127.0.0.1:{os.getenv('PORT','8000')}/mcp")
YES={"yes","confirm","yes please","place order","yes order it","haan","ha","han","confirm order","haanji","haan ji","theek hai","ok","okay","sure"}
NO={"no","no thanks","cancel","not now","nahi","nahin","nope"}
_locks=weakref.WeakValueDictionary()
def event(kind,**kwargs):return {"type":kind,**kwargs}
class ToolFailure(Exception):pass
@asynccontextmanager
async def connect(token):
    failure=None
    async with httpx.AsyncClient(headers={"Authorization":"Bearer "+token},timeout=30,trust_env=False) as http:
        async with streamable_http_client(MCP_URL,http_client=http) as (read,write,_):
            async with ClientSession(read,write) as session:
                await session.initialize()
                try:yield session
                except (ToolFailure,ValueError) as exc:failure=exc
    if failure:raise failure
async def call(session,name,args):
    r=await session.call_tool(name,args)
    if r.isError:raise ToolFailure(" ".join(getattr(c,"text","") for c in r.content))
    result=r.structuredContent if r.structuredContent is not None else json.loads(r.content[0].text)
    if isinstance(result,dict) and set(result)=={"result"}:return result["result"]
    return result
def candidates(result):
    return [{**d,"restaurant_name":r["name"],"cuisine":r["cuisine"]} for r in result["restaurants"] for d in r["matching_dishes"]]
def choose(rows,preferred=None,light=False):
    # Rating, ETA, and price are deterministic; only tie-break toward the user's preference.
    return sorted(rows,key=lambda d:(0 if preferred and preferred in d["name"].lower() else 1,
       d["spice_level"] if light else 0,-d["rating"],d["eta_minutes"],d["price"],d["id"]))
def summary(d,n):return f"{n} × {d['name']} from {d['restaurant_name']} — ₹{d['price']*n}, {d['eta_minutes']} min"
def current_meal():
    h=datetime.now(ZoneInfo("Asia/Kolkata")).hour
    return "breakfast" if 5<=h<11 else "lunch" if 11<=h<16 else "snack" if 16<=h<19 else "dinner"
def restrict(q,ctx):
    old=ctx.get("constraints",{})
    q={**q}
    q["allergens"]=normalize_allergens(old.get("allergens",[])+q.get("allergens",[]))
    for k in ("diet","max_price","max_eta"):
        if k not in q and k in old:q[k]=old[k]
    return q
def save_constraints(ctx,q):
    ctx["constraints"]={k:q[k] for k in ("diet","allergens","max_price","max_eta") if k in q}
def offer_state(ctx,cart,options,quantity,q,reason,swap=None,needs_budget=False):
    ctx["offer"]={"options":options[:3],"quantity":quantity,"q":q,"version":cart["version"],"reason":reason,"swap":swap,"needs_budget":needs_budget}
    return ctx
def option_text(options,n):
    return "\n".join(f"{i+1}. {summary(d,n)}" for i,d in enumerate(options[:3]))
def choice_text(items):
    return "\n".join(f"{i+1}. {item['name']} ({item['restaurant_name']})" for i,item in enumerate(items))
def pick_cart_item(items,text):
    n=re.fullmatch(r"(?:option\s*|number\s*|choose\s*)?(\d+)",text)
    if n:
        i=int(n.group(1))-1
        return items[i] if 0<=i<len(items) else None
    text=re.sub(r"^(?:the |choose |select )+","",text).strip()
    matches=[i for i in items if text and (text in i["name"].lower() or text==i["restaurant_name"].lower())]
    return matches[0] if len(matches)==1 else None
def defer_cart_choice(ctx,cart,items,kind,**details):
    ctx["cart_choice"]={"ids":[i["id"] for i in items],"version":cart["version"],"kind":kind,**details}
async def chat(uid,token,text):
    lock=_locks.get(uid)
    if lock is None:lock=asyncio.Lock();_locks[uid]=lock
    async with lock:
        async for e in _chat(uid,token,text):yield e
async def _chat(uid,token,text):
    pending,ctx=store.convo(uid);lower=text.lower().strip().rstrip(".!?")
    profile=store.get_profile(uid)
    try:
      async with connect(token) as session:
        if lower in YES and pending:
            yield event("tool",name="place_order",detail="Verifying exact cart and expiring consent")
            result=await call(session,"place_order",{"confirmation_id":pending})
            if result["requires_extra_confirmation"]:
                store.save_convo(uid,result["confirmation_id"],ctx)
                yield event("reply",text=result["message"]+" Reply yes again to proceed.",outcome="reconfirm");return
            store.save_convo(uid,None,{"last_order":result["order"]["order_id"]})
            yield event("order",order=result["order"])
            yield event("reply",text="Order placed! I'll keep you updated.",outcome="placed");return
        if lower in NO:
            ctx.pop("offer",None);ctx.pop("clarification",None);ctx.pop("cart_choice",None)
            store.save_convo(uid,None,ctx)
            yield event("reply",text="Okay, I won't place an order. Your cart is still saved.",outcome="declined");return
        if "track" in lower or "where is my order" in lower or "cancel order" in lower:
            ctx.pop("offer",None);ctx.pop("clarification",None);ctx.pop("cart_choice",None)
            store.save_convo(uid,None,ctx)
            m=re.search(r"TG-[A-Fa-f0-9]+",text);oid=m.group(0).upper() if m else ctx.get("last_order")
            if not oid:
                yield event("tool",name="order_history",detail="Finding your most recent order")
                h=await call(session,"order_history",{"limit":1})
                oid=h["orders"][0]["order_id"] if h["orders"] else None
            if not oid:yield event("reply",text="Which order ID should I check?",outcome="clarify");return
            name="cancel_order" if "cancel" in lower else "track_order"
            yield event("tool",name=name,detail="Checking your order")
            order=await call(session,name,{"order_id":oid});yield event("order",order=order)
            yield event("reply",text=f"Order {oid}: {order['status'].replace('_',' ').title()}.",outcome="tracking");return
        if lower in ("clear cart","empty cart","start over","remove everything"):
            yield event("tool",name="clear_cart",detail="Removing all cart items and temporary preferences")
            cart=await call(session,"clear_cart",{})
            store.save_convo(uid,None,{"last_order":ctx.get("last_order")})
            yield event("cart",cart=cart);yield event("reply",text="Cart cleared. What would you like to order?",outcome="cleared");return
        # Non-confirmation turns revoke conversational approval.
        store.save_convo(uid,None,ctx)
        yield event("tool",name="view_cart",detail="Reading your current cart")
        cart=await call(session,"view_cart",{})
        if not cart["items"] and not ctx.get("offer") and not ctx.get("clarification"):ctx.pop("constraints",None)
        forced_edit=None;forced_swap=None
        choice=ctx.pop("cart_choice",None)
        if choice:
            if choice["version"]!=cart["version"]:
                store.save_convo(uid,None,ctx)
                yield event("reply",text="Your cart changed while I was waiting. Please repeat the edit.",outcome="clarify");return
            items=[i for i in cart["items"] if i["id"] in choice["ids"]]
            item=pick_cart_item(items,lower)
            if not item:
                ctx["cart_choice"]=choice;store.save_convo(uid,None,ctx)
                yield event("reply",text="Which of these cart dishes did you mean?\n"+choice_text(items),outcome="clarify");return
            if choice["kind"]=="edit":
                forced_edit=(item,choice["quantity"]);lower="";text=""
            else:
                forced_swap=item;text=choice["text"];lower=text.lower().strip().rstrip(".!?")
        # A choice is not an order approval. A separate preview and yes are always needed.
        offered=ctx.pop("offer",None);selector=re.fullmatch(r"(?:option\s*|choose\s*|number\s*)?([123])",lower)
        if offered and (lower in YES or selector):
            if offered["version"]!=cart["version"]:
                store.save_convo(uid,None,ctx)
                yield event("reply",text="Your cart changed since those options were shown. Please ask me to find them again.",outcome="clarify");return
            index=int(selector.group(1))-1 if selector else 0
            if index>=len(offered["options"]):
                ctx["offer"]=offered;store.save_convo(uid,None,ctx)
                yield event("reply",text="Please choose one of the displayed options.",outcome="clarify");return
            selected=offered["options"][index];q=offered["q"];quantity=offered["quantity"];swap=offered.get("swap")
            # Explicit acceptance of an exact displayed quote permits a proposal above the default,
            # never above a hard user-specified maximum.
            if offered["needs_budget"]:q["max_price"]=selected["price"]*quantity+cart["total"]-(swap["line_total"] if swap else 0)
        elif lower in YES or selector:
            store.save_convo(uid,None,ctx)
            yield event("reply",text="There is no active preview or option to confirm. What would you like to order?",outcome="clarify");return
        else:
            selected=None;swap=None
            if lower in ("preview cart","checkout","review cart","show cart","view cart"):
                if not cart["items"]:yield event("reply",text="Your cart is empty. What would you like?",outcome="clarify");return
                q={};quantity=0
            else:
                edit=re.search(r"(?:make it|change (?:it|quantity) to|set quantity to)\s+(one|two|three|four|five|\d+|do|teen)",lower)
                named_edit=re.search(r"(?:make|change)\s+(.+?)\s+(?:to\s+)?(one|two|three|four|five|\d+)$",lower)
                remove=re.search(r"\bremove\s+(.+)",lower)
                if edit or named_edit or remove or forced_edit:
                    if forced_edit:
                        item,n=forced_edit
                    else:
                        target=named_edit.group(1) if named_edit and not edit else remove.group(1) if remove else None
                        matches=[i for i in cart["items"] if not target or target in i["name"].lower()]
                        n=0 if remove else number((edit or named_edit).group(1 if edit else 2))
                        if n is None or not 0<=n<=100:
                            yield event("reply",text="Please choose a quantity from 0 to 100.",outcome="clarify");return
                        if len(matches)!=1:
                            if not cart["items"]:
                                if n:
                                    ctx["clarification"]={"quantity":n,"explicit_quantity":True};store.save_convo(uid,None,ctx)
                                yield event("reply",text="Your cart is empty. Which dish would you like"+(f" {n} of?" if n else " to find?"),outcome="clarify");return
                            matches=matches or cart["items"]
                            defer_cart_choice(ctx,cart,matches,"edit",quantity=n);store.save_convo(uid,None,ctx)
                            yield event("reply",text="Which dish would you like me to change?\n"+choice_text(matches),outcome="clarify");return
                        item=matches[0]
                    new_total=cart["total"]-item["line_total"]+item["price"]*n
                    cap=ctx.get("constraints",{}).get("max_price",profile.budget)
                    if new_total>cap:
                        ctx["clarification"]={"edit_id":item["id"],"quantity":n,"required":new_total,"version":cart["version"]};store.save_convo(uid,None,ctx)
                        yield event("reply",text=f"That would cost ₹{new_total}, above your ₹{cap} limit. What total budget should I use?",outcome="clarify");return
                    yield event("tool",name="edit_cart",detail=f"Setting {item['name']} quantity to {n}")
                    cart=await call(session,"edit_cart",{"dish_id":item["id"],"quantity":n})
                    q={};quantity=0
                    if not cart["items"]:yield event("cart",cart=cart);yield event("reply",text="Your cart is now empty.",outcome="cleared");return
                elif any(x in lower for x in ("my usual","same as last","order again","usual order")):
                    yield event("tool",name="usual_items",detail="Checking favorites against your current preferences")
                    usual=await call(session,"usual_items",{})
                    if not usual:
                        yield event("reply",text="I don't have a compatible past order yet. Which cuisine are you craving?",outcome="clarify");return
                    options=[{**i["dish"],"restaurant_name":i["restaurant_name"]} for i in usual[:3]]
                    q=restrict({},ctx);quantity=1
                    offer_state(ctx,cart,options,quantity,q,"usual")
                    store.save_convo(uid,None,ctx)
                    yield event("options",options=options,quantity=quantity)
                    yield event("reply",text="Your usual dishes, checked against your current profile:\n"+option_text(options,quantity)+"\nWhich would you like? Reply with its number.",outcome="options");return
                else:
                    clarification=ctx.pop("clarification",{})
                    # A bare amount is meaningful only when the previous question asked for a budget.
                    bare=re.fullmatch(r"(?:₹|rs\.?\s*)?(\d[\d,]*)",lower)
                    if bare and ("edit_id" in clarification or clarification.get("budget_question")):
                        text="budget "+bare.group(1);lower=text
                    intent,usage=await interpret(text,clarification);yield event("usage",**usage)
                    q=intent.model_dump(exclude_none=True,exclude_defaults=True);q=restrict(q,ctx)
                    if q.pop("quantity_overflow",False):
                        yield event("reply",text="Please choose a quantity from 1 to 100 per dish.",outcome="clarify");return
                    if "edit_id" in clarification and q.get("max_price"):
                        if clarification["version"]!=cart["version"] or q["max_price"]<clarification["required"]:
                            if clarification["version"]==cart["version"]:
                                ctx["clarification"]=clarification;store.save_convo(uid,None,ctx)
                                yield event("reply",text=f"That budget is still too low. What total budget of at least ₹{clarification['required']} should I use?",outcome="clarify");return
                            yield event("reply",text="The cart changed. Please give a new quantity.",outcome="clarify");return
                        yield event("tool",name="set_cart_policy",detail="Saving the explicitly approved total budget")
                        await call(session,"set_cart_policy",{"max_total":q["max_price"]})
                        if q["max_price"]>profile.budget:commerce.approve_spending(uid,q["max_price"])
                        yield event("tool",name="edit_cart",detail="Updating the requested quantity")
                        cart=await call(session,"edit_cart",{"dish_id":clarification["edit_id"],"quantity":clarification["quantity"],"budget_override":q["max_price"] if q["max_price"]>profile.budget else None})
                        save_constraints(ctx,q);quantity=0
                    else:
                        if "edit_id" in clarification:
                            ctx["clarification"]=clarification;store.save_convo(uid,None,ctx)
                            yield event("reply",text=f"What total budget of at least ₹{clarification['required']} should I use?",outcome="clarify");return
                        if clarification:q={**{k:v for k,v in clarification.items() if k!="budget_question"},**q}
                        if lower in ("something nice","anything","surprise me","i am hungry","kuch accha","kuch achha"):
                            ctx["clarification"]={};store.save_convo(uid,None,ctx)
                            yield event("reply",text="What are you in the mood for — a cuisine, a dish, or a budget?",outcome="clarify");return
                        is_swap="swap" in lower or ("less spicy" in lower and cart["items"])
                        if is_swap:
                            targets=[i for i in cart["items"] if i["name"].lower().split(" (")[0] in lower or ("paneer" in lower and "paneer" in i["name"].lower())]
                            target=forced_swap or (targets[0] if len(targets)==1 else None)
                            if not target and len(cart["items"])==1:target=cart["items"][0]
                            if not target:
                                if not cart["items"]:
                                    yield event("reply",text="Your cart is empty. Which dish would you like?",outcome="clarify");return
                                matches=targets or cart["items"]
                                defer_cart_choice(ctx,cart,matches,"swap",text=text);store.save_convo(uid,None,ctx)
                                yield event("reply",text="Which dish should I swap?\n"+choice_text(matches),outcome="clarify");return
                            swap=target;q["quantity"]=swap["quantity"]
                            if "less spicy" in lower:q.pop("query",None);q["spice_max"]=min(2,max(0,swap["spice_level"]-1));q.pop("spice_min",None)
                        meal=next((x for x in ("breakfast","lunch","dinner","snack","nashta") if x in lower),None)
                        if "time of day" in lower or "right now" in lower or "recommend now" in lower:meal=current_meal();q["browse"]=True
                        if meal=="breakfast" or meal=="nashta":q.setdefault("cuisine","South Indian")
                        if meal=="snack":q.setdefault("cuisine","Street Food")
                        if not any(q.get(k) for k in ("query","cuisine","diet","max_price","max_eta","spice_min","spice_max","restaurant_name","allergens")) and not meal:
                            ctx["clarification"]=q;store.save_convo(uid,None,ctx)
                            yield event("reply",text="What cuisine, dish, or budget would you prefer?",outcome="clarify");return
                        quantity=q.get("quantity",1)
                        # Keep explicit dietary/allergy exclusions. Never silently substitute exact requests.
                        extra=set(profile.allergens)|set(q.get("allergens",[]))
                        forbidden=("egg" in q.get("query","") and "egg" in extra) or (any(w in lower for w in ("prawn","shrimp","shellfish")) and "shellfish" in extra and q.get("query"))
                        limit=q.get("max_price",profile.budget)
                        bulk=q.get("explicit_quantity") and quantity>=5 and "max_price" not in q
                        remaining=limit-cart["total"]+(swap["line_total"] if swap else 0)
                        args={k:v for k,v in q.items() if k in ("query","cuisine","diet","max_eta","spice_min","spice_max","allergens","restaurant_name")}
                        args.update(max_price=100000 if bulk else max(0,remaining),quantity=quantity,limit=30)
                        yield event("tool",name="search_restaurants",detail="Finding safe, available dishes that fit your request")
                        search=await call(session,"search_restaurants",args)
                        found=choose(candidates(search),light="light" in lower)
                        if swap:found=[d for d in found if d["id"]!=swap["id"]]
                        # For impossible named requests, offer concrete alternatives without silently substituting.
                        if not found or forbidden:
                            alt={k:v for k,v in args.items() if k not in ("query","restaurant_name","cuisine")}
                            if q.get("query") and "paneer" in q["query"]:alt["query"]="paneer"
                            elif q.get("query") and "chicken" in q["query"]:alt["query"]="chicken"
                            suffix=re.search(r"\b(\d+)$",q.get("restaurant_name",""))
                            if suffix:alt["restaurant_name"]=suffix.group(1)
                            yield event("tool",name="search_restaurants",detail="Checking alternatives without relaxing safety restrictions")
                            found_alt=choose(candidates(await call(session,"search_restaurants",alt)),light="light" in lower)
                            if suffix:
                                exact=[d for d in found_alt if d["restaurant_name"].endswith(" "+suffix.group(1))]
                                found_alt=exact or found_alt
                            if bulk:found_alt.sort(key=lambda d:(d["price"]*quantity<=2000,-d["rating"],d["price"]))
                            if swap:found_alt=[d for d in found_alt if d["id"]!=swap["id"]]
                            if found_alt:
                                options=found_alt[:3];offer_state(ctx,cart,options,quantity,q,"alternative",swap,bulk)
                                store.save_convo(uid,None,ctx);yield event("options",options=options,quantity=quantity)
                                reason="That exact dish conflicts with your allergy." if forbidden else "I couldn't find an exact match in your city under those constraints."
                                yield event("reply",text=reason+" Here are compatible alternatives, not the original request:\n"+option_text(options,quantity)+"\nWould you like option 1, 2 or 3? I won't add anything until you choose.",outcome="alternative");return
                            # Only discover a higher-price quote; don't add it or loosen the user's cap.
                            if remaining>0 and not bulk:
                                alt["max_price"]=100000
                                yield event("tool",name="search_restaurants",detail="Checking whether a different budget would help")
                                quotes=sorted(candidates(await call(session,"search_restaurants",alt)),key=lambda d:(d["price"],-d["rating"]))
                                if quotes:
                                    quote=quotes[0];ctx["clarification"]={**q,"budget_question":True};store.save_convo(uid,None,ctx)
                                    yield event("reply",text=f"No exact safe match fits your ₹{limit} limit. The least expensive compatible alternative I found is {summary(quote,quantity)}. Would you prefer to keep your budget or explicitly increase it?",outcome="clarify");return
                            store.save_convo(uid,None,ctx)
                            yield event("reply",text="No compatible alternative is available within your constraints. Would you like to try another dish?",outcome="refused");return
                        if bulk or q.get("browse"):
                            options=found[:3];offer_state(ctx,cart,options,quantity,q,"bulk" if bulk else "suggestion",swap,bulk)
                            store.save_convo(uid,None,ctx);yield event("options",options=options,quantity=quantity)
                            yield event("reply",text=("Here's a quote for your requested quantity:" if bulk else "Here are some options:")+"\n"+option_text(options,quantity)+"\nWhich option would you like me to add?",outcome="options");return
                        selected=found[0]
        if selected is not None:
            limit=q.get("max_price",profile.budget)
            new_total=cart["total"]-(swap["line_total"] if swap else 0)+selected["price"]*quantity
            if new_total>limit:raise ToolFailure("The selected option exceeds the current budget")
            yield event("tool",name="get_menu",detail="Rechecking the selected dish on the current menu")
            menu=await call(session,"get_menu",{"restaurant_id":selected["restaurant_id"]})
            if selected["id"] not in {d["id"] for d in menu["dishes"]}:raise ToolFailure("Selected item unavailable")
            constraints={k:q[k] for k in ("allergens","diet","max_eta") if q.get(k)}
            if q.get("max_price"):constraints["max_total"]=q["max_price"]
            if constraints:
                yield event("tool",name="set_cart_policy",detail="Enforcing your request constraints in commerce code")
                await call(session,"set_cart_policy",constraints)
            args={"dish_id":selected["id"],"quantity":quantity}
            name="edit_cart" if swap else "add_to_cart"
            if swap:args["remove_dish_id"]=swap["id"]
            if new_total>profile.budget:
                # A quote selection or literal user budget is the sole authority to raise the cap.
                commerce.approve_spending(uid,limit)
                args["budget_override"]=limit
            yield event("tool",name=name,detail=f"{quantity} × {selected['name']}")
            cart=await call(session,name,args);save_constraints(ctx,q)
        yield event("cart",cart=cart)
        yield event("tool",name="preview_order",detail="Creating an expiring confirmation for this exact cart")
        preview=await call(session,"preview_order",{})
        ctx.pop("offer",None);ctx.pop("clarification",None);ctx.pop("cart_choice",None)
        store.save_convo(uid,preview["confirmation_id"],ctx)
        label=", ".join(f"{i['quantity']} × {i['name']}" for i in cart["items"])
        note=" This exceeds your default budget or ₹2,000, so I'll ask you to confirm twice." if preview["requires_extra_confirmation"] else ""
        yield event("reply",text=f"Your cart: {label}. Total ₹{cart['total']}, estimated delivery {cart['eta_minutes']} min.{note} Reply yes to confirm, or tell me what to change.",outcome="preview")
    except (ToolFailure,ValueError) as exc:
        yield event("reply",text=f"I couldn't complete that safely: {str(exc)[:250]}. Please change your request or preview again.",outcome="refused")
    except Exception:
        import logging;logging.getLogger(__name__).exception("Genie turn failed")
        yield event("reply",text="Genie couldn't complete the request. Please try again.",outcome="error")
