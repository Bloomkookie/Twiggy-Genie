"""All mutations use the same transactional checks, regardless of caller."""
import time,secrets,json,os
from collections import Counter
from . import store,catalog as cat
from .models import *
class Rejected(ValueError): pass
def policy_from(c,uid):
    row=c.execute("SELECT policy FROM cart_policies WHERE user_id=?",(uid,)).fetchone()
    return CartPolicy.model_validate_json(row["policy"]) if row else CartPolicy()
def policy(uid):
    with store.txn() as c:return policy_from(c,uid)
def set_policy(uid,allergens=None,diet=None,max_total=None,max_eta=None):
    """Tighten allergens; explicit budgets/ETAs can be changed by a user request."""
    with store.txn(True) as c:
        old=policy_from(c,uid)
        merged=CartPolicy(allergens=old.allergens+(allergens or []),
          diet=diet or old.diet,max_total=max_total if max_total is not None else old.max_total,
          max_eta=max_eta if max_eta is not None else old.max_eta)
        # Never silently relax an additional diet. Clear cart before changing it.
        if old.diet and diet and old.diet!=diet:
            if old.diet=="jain" or old.diet=="veg" and diet in ("eggetarian","nonveg") or old.diet=="eggetarian" and diet=="nonveg":
                raise Rejected("Clear the cart to relax a previous dietary preference")
        c.execute("INSERT INTO cart_policies VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET policy=excluded.policy",(uid,merged.model_dump_json()))
        cart_from(c,uid,True)
        store.invalidate(c,uid)
        return merged
def clear(uid):
    with store.txn(True) as c:
        c.execute("DELETE FROM cart WHERE user_id=?",(uid,))
        c.execute("DELETE FROM cart_policies WHERE user_id=?",(uid,))
        c.execute("UPDATE users SET budget_override=NULL WHERE id=?",(uid,))
        store.invalidate(c,uid)
        return cart_from(c,uid)
def search(uid,query="",cuisine=None,veg=None,diet=None,max_price=None,min_rating=None,max_eta=None,spice_min=None,spice_max=None,allergens=None,restaurant_name=None,limit=12,quantity=1):
    p=store.get_profile(uid)
    pol=policy(uid)
    rs=[]
    for r in cat.RESTAURANTS.values():
        if r.city!=p.city or not r.is_open: continue
        if cuisine and cuisine.casefold()!=r.cuisine.casefold(): continue
        if restaurant_name and restaurant_name.casefold() not in r.name.casefold():continue
        if min_rating is not None and r.rating<min_rating:continue
        rows=[]
        for d in cat.MENUS[r.id]:
            if not cat.compatible(d,p,(allergens or [])+pol.allergens,diet) or not cat.compatible(d,p,[],pol.diet):continue
            if veg is True and d.veg_type!="veg":continue
            if veg is False and d.veg_type=="veg":continue
            if query and not all(w.casefold() in d.name.casefold() for w in query.split()):continue
            if d.price*quantity>(max_price if max_price is not None else pol.max_total or p.budget):continue
            if spice_min is not None and d.spice_level<spice_min:continue
            if spice_max is not None and d.spice_level>spice_max:continue
            item=cat.result(d,p)
            if (max_eta is not None and item.eta_minutes>max_eta) or (pol.max_eta and item.eta_minutes>pol.max_eta):continue
            rows.append(item)
        if rows:
            rows.sort(key=lambda d:(-d.rating,d.eta_minutes,d.price,d.id))
            rs.append(RestaurantResult(**r.model_dump(),matching_dishes=rows[:8]))
    rs.sort(key=lambda r:(-r.matching_dishes[0].rating,r.matching_dishes[0].eta_minutes,r.id))
    return SearchResult(restaurants=rs[:limit],total_matches=len(rs))
def menu(uid,restaurant_id):
    p=store.get_profile(uid)
    r=cat.RESTAURANTS.get(restaurant_id)
    if r is None or r.city!=p.city:raise Rejected("Restaurant unavailable in your city")
    return MenuResult(restaurant=r,dishes=[cat.result(d,p) for d in cat.MENUS[r.id] if cat.compatible(d,p)])
def cart_from(c,uid,validate=False):
    u,p=store.user(c,uid)
    pol=policy_from(c,uid)
    items=[]
    for row in c.execute("SELECT dish_id,quantity FROM cart WHERE user_id=? ORDER BY dish_id",(uid,)):
        d=cat.DISHES[row["dish_id"]]; r=cat.RESTAURANTS[d.restaurant_id]
        if validate and (not r.is_open or r.city!=p.city or not cat.compatible(d,p,pol.allergens,pol.diet) or (pol.max_eta and cat.eta(d,p)>pol.max_eta)):raise Rejected("Cart contains an unavailable or incompatible item")
        items.append(CartLine(**cat.result(d,p).model_dump(),quantity=row["quantity"],line_total=d.price*row["quantity"],restaurant_name=r.name))
    total=sum(x.line_total for x in items)
    if validate and pol.max_total is not None and total>pol.max_total:raise Rejected("Cart exceeds the explicit request budget")
    if validate and total>max(p.budget,u["budget_override"] or 0):raise Rejected("Cart exceeds authorized budget")
    return Cart(items=items,total=total,budget=p.budget,eta_minutes=max((i.eta_minutes for i in items),default=0),version=u["version"],over_budget=total>p.budget)
def view(uid):
    with store.txn() as c:return cart_from(c,uid)
def approve_spending(uid,limit):
    """Trusted chat control plane only: call after explicit user budget or quote acceptance.

    MCP callers cannot grant themselves this capability. A higher profile budget
    can instead be set by the user in their separately authenticated profile.
    This grant lasts for the current cart and is reset on clear/place/profile change.
    """
    with store.txn(True) as c:
        u,p=store.user(c,uid)
        pol=policy_from(c,uid)
        if not p.budget<limit<=100000 or not pol.max_total or limit>pol.max_total:
            raise Rejected("Invalid spending approval")
        c.execute("UPDATE users SET budget_override=? WHERE id=?",(limit,uid))
        store.invalidate(c,uid)

def modify(uid,dish_id,quantity,replace=False,budget_override=None,remove_dish_id=None):
    if not 0<=quantity<=100:raise Rejected("Quantity must be 0–100")
    with store.txn(True) as c:
        u,p=store.user(c,uid)
        if budget_override is not None:
            if budget_override<p.budget or budget_override>100000:raise Rejected("Invalid budget override")
            pol=policy_from(c,uid)
            if not pol.max_total or budget_override>pol.max_total:raise Rejected("Set an explicit user-approved cart spending limit before requesting an override")
            if budget_override>(u["budget_override"] or 0):
                raise Rejected("Higher spending limit is not authorized. Confirm the amount in Genie or update your profile budget yourself.")
        if remove_dish_id:c.execute("DELETE FROM cart WHERE user_id=? AND dish_id=?",(uid,remove_dish_id))
        if dish_id not in cat.DISHES:raise Rejected("Unknown dish")
        d=cat.DISHES[dish_id];r=cat.RESTAURANTS[d.restaurant_id]
        old=c.execute("SELECT quantity FROM cart WHERE user_id=? AND dish_id=?",(uid,dish_id)).fetchone()
        n=quantity if replace else quantity+(old["quantity"] if old else 0)
        if n>100:raise Rejected("Quantity limit exceeded")
        if n:
            if r.city!=p.city or not r.is_open:raise Rejected("Restaurant is closed or outside your city")
            if not cat.compatible(d,p):raise Rejected("Dish conflicts with your diet or listed allergens")
            c.execute("INSERT INTO cart VALUES(?,?,?) ON CONFLICT(user_id,dish_id) DO UPDATE SET quantity=excluded.quantity",(uid,dish_id,n))
        else:c.execute("DELETE FROM cart WHERE user_id=? AND dish_id=?",(uid,dish_id))
        cart_from(c,uid,True) # any failure rolls back the whole mutation
        store.invalidate(c,uid)
        return cart_from(c,uid)
def new_confirmation(c,uid,cart,stage):
    key=secrets.token_urlsafe(32); expires=int(time.time())+300
    c.execute("UPDATE confirmations SET used=1 WHERE user_id=?",(uid,))
    c.execute("INSERT INTO confirmations(hash,user_id,version,total,expires,stage) VALUES(?,?,?,?,?,?)",(store.digest(key),uid,cart.version,cart.total,expires,stage))
    return key,expires
def preview(uid):
    with store.txn(True) as c:
        cart=cart_from(c,uid,True)
        if not cart.items:raise Rejected("Cart is empty")
        key,expires=new_confirmation(c,uid,cart,1)
        return Preview(cart=cart,confirmation_id=key,expires_at=expires,requires_extra_confirmation=cart.total>2000 or cart.over_budget)
def place(uid,confirmation_id):
    with store.txn(True) as c:
        cart=cart_from(c,uid,True)
        r=c.execute("SELECT * FROM confirmations WHERE hash=? AND user_id=?",(store.digest(confirmation_id),uid)).fetchone()
        if not r or r["used"] or r["expires"]<=time.time() or r["version"]!=cart.version or r["total"]!=cart.total or not cart.items:raise Rejected("Invalid, expired, or stale confirmation. Preview the cart again.")
        if (cart.total>2000 or cart.over_budget) and r["stage"]==1:
            key,_=new_confirmation(c,uid,cart,2)
            return Placement(confirmation_id=key,requires_extra_confirmation=True,message="This exceeds your normal budget or ₹2,000. Please explicitly confirm again.")
        _,p=store.user(c,uid)
        order=Order(order_id="TG-"+secrets.token_hex(5).upper(),status="PLACED",items=cart.items,total=cart.total,address=p.address or p.city,placed_at=time.time(),eta_minutes=cart.eta_minutes)
        c.execute("INSERT INTO orders(id,user_id,snapshot,placed_at) VALUES(?,?,?,?)",(order.order_id,uid,order.model_dump_json(),order.placed_at))
        c.execute("DELETE FROM cart WHERE user_id=?",(uid,))
        c.execute("DELETE FROM cart_policies WHERE user_id=?",(uid,))
        c.execute("UPDATE users SET budget_override=NULL WHERE id=?",(uid,))
        store.invalidate(c,uid)
        return Placement(order=order,message="Order placed successfully.")
STATES=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]
STAGE_SECONDS=max(1,min(120,float(os.getenv("TWIGGY_STAGE_SECONDS","12"))))
def status(row):
    if row["status"]=="CANCELLED":return "CANCELLED"
    # Demo accelerates lifecycle: 12 seconds per stage, derived from persistent timestamp.
    return STATES[min(4,max(0,int((time.time()-row["placed_at"])/STAGE_SECONDS)))]
def track(uid,order_id):
    with store.txn() as c:
        row=c.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(order_id,uid)).fetchone()
        if not row:raise Rejected("Order not found")
        return Order.model_validate_json(row["snapshot"]).model_copy(update={"status":status(row)})
def cancel(uid,order_id):
    with store.txn(True) as c:
        row=c.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(order_id,uid)).fetchone()
        if not row:raise Rejected("Order not found")
        if status(row) not in ("PLACED","ACCEPTED","CANCELLED"):raise Rejected("Too late to cancel this order")
        c.execute("UPDATE orders SET status='CANCELLED' WHERE id=? AND user_id=?",(order_id,uid))
        return Order.model_validate_json(row["snapshot"]).model_copy(update={"status":"CANCELLED"})

def history(uid,limit=10):
    with store.txn() as c:
        rows=c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY placed_at DESC LIMIT ?",(uid,limit)).fetchall()
        return OrderHistory(orders=[Order.model_validate_json(r["snapshot"]).model_copy(update={"status":status(r)}) for r in rows])
def usual(uid):
    p=store.get_profile(uid)
    pol=policy(uid)
    counts=Counter()
    for order in history(uid,50).orders:
        if order.status!="CANCELLED":
            counts.update(x.id for x in order.items)
    suggestions=[]
    for did,n in counts.most_common():
        d=cat.DISHES.get(did)
        if not d:continue
        r=cat.RESTAURANTS[d.restaurant_id]
        if r.is_open and r.city==p.city and cat.compatible(d,p,pol.allergens,pol.diet) and d.price<=(pol.max_total or p.budget) and (not pol.max_eta or cat.eta(d,p)<=pol.max_eta):
            suggestions.append(UsualItem(dish=cat.result(d,p),restaurant_name=r.name,times_ordered=n))
    return suggestions[:5]
