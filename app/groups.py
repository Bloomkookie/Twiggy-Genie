"""Shared draft carts. A group invitation grants membership, never an account token.

Each friend authenticates independently. Only the owner can import into their
checkout cart; all items are revalidated in one transaction.
"""
import secrets,time
from . import store,commerce as c,catalog as cat
from .models import CartPolicy
from pydantic import BaseModel
class GroupLine(BaseModel):
    dish_id:str
    name:str
    restaurant_name:str
    quantity:int
    total:int
    mine:bool
class Group(BaseModel):
    group_id:str
    title:str
    city:str
    owner:bool
    closed:bool
    members:int
    total:int
    budget:int
    items:list[GroupLine]
def allowed(cn,gid,uid,owner=False):
    g=cn.execute("SELECT * FROM groups WHERE id=?",(gid,)).fetchone()
    if not g or not cn.execute("SELECT 1 FROM group_members WHERE group_id=? AND user_id=?",(gid,uid)).fetchone():raise c.Rejected("Group not found or you are not a member")
    if owner and g["owner_id"]!=uid:raise c.Rejected("Only the group's owner can do that")
    return g
def inspect(cn,g,uid):
    _,p=store.user(cn,g["owner_id"])
    lines=[]
    for row in cn.execute("SELECT * FROM group_items WHERE group_id=? ORDER BY dish_id,user_id",(g["id"],)):
        d=cat.DISHES[row["dish_id"]];r=cat.RESTAURANTS[d.restaurant_id]
        lines.append(GroupLine(dish_id=d.id,name=d.name,restaurant_name=r.name,quantity=row["quantity"],total=row["quantity"]*d.price,mine=row["user_id"]==uid))
    return Group(group_id=g["id"],title=g["title"],city=p.city,owner=g["owner_id"]==uid,closed=bool(g["closed"]),members=cn.execute("SELECT count(*) FROM group_members WHERE group_id=?",(g["id"],)).fetchone()[0],total=sum(i.total for i in lines),budget=p.budget,items=lines)
def create(uid,title):
    gid=secrets.token_urlsafe(10);invite=secrets.token_urlsafe(24)
    with store.txn(True) as cn:
        cn.execute("INSERT INTO groups(id,owner_id,invite_hash,created,title) VALUES(?,?,?,?,?)",(gid,uid,store.digest(invite),time.time(),title))
        cn.execute("INSERT INTO group_members VALUES(?,?)",(gid,uid))
        return {"group":inspect(cn,allowed(cn,gid,uid),uid).model_dump(),"invite":invite}
def join(uid,invite):
    with store.txn(True) as cn:
        g=cn.execute("SELECT * FROM groups WHERE invite_hash=?",(store.digest(invite),)).fetchone()
        if not g or g["closed"] or time.time()-g["created"]>86400:raise c.Rejected("Invitation expired or invalid")
        _,guest=store.user(cn,uid);_,host=store.user(cn,g["owner_id"])
        if guest.city!=host.city:raise c.Rejected("Group members must be in the owner's delivery city")
        cn.execute("INSERT OR IGNORE INTO group_members VALUES(?,?)",(g["id"],uid))
        return inspect(cn,g,uid)
def view(uid,gid):
    with store.txn() as cn:return inspect(cn,allowed(cn,gid,uid),uid)
def safe(d,guest,host,pol):
    r=cat.RESTAURANTS[d.restaurant_id]
    return r.is_open and r.city==guest.city==host.city and cat.compatible(d,guest) and cat.compatible(d,host,pol.allergens,pol.diet) and (not pol.max_eta or cat.eta(d,host)<=pol.max_eta)
def menu(uid,gid,query=""):
    with store.txn() as cn:
        g=allowed(cn,gid,uid);_,guest=store.user(cn,uid);_,host=store.user(cn,g["owner_id"])
        pol=c.policy_from(cn,g["owner_id"])
        rows=[]
        for d in cat.DISHES.values():
            if query and query.lower() not in d.name.lower():continue
            if safe(d,guest,host,pol):
                rows.append({**cat.result(d,host).model_dump(),"restaurant_name":cat.RESTAURANTS[d.restaurant_id].name})
        return sorted(rows,key=lambda d:(-d["rating"],d["price"],d["id"]))[:45]
def edit(uid,gid,did,quantity):
    with store.txn(True) as cn:
        g=allowed(cn,gid,uid)
        if g["closed"]:raise c.Rejected("Group is closed")
        _,guest=store.user(cn,uid);_,host=store.user(cn,g["owner_id"])
        d=cat.DISHES.get(did);pol=c.policy_from(cn,g["owner_id"])
        if not d or not 0<=quantity<=100:raise c.Rejected("Invalid dish or quantity")
        if quantity:
            if not safe(d,guest,host,pol):raise c.Rejected("Dish conflicts with a group member's profile or is unavailable")
            cn.execute("INSERT INTO group_items VALUES(?,?,?,?) ON CONFLICT(group_id,user_id,dish_id) DO UPDATE SET quantity=excluded.quantity",(gid,uid,did,quantity))
        else:cn.execute("DELETE FROM group_items WHERE group_id=? AND user_id=? AND dish_id=?",(gid,uid,did))
        result=inspect(cn,g,uid)
        if result.total>min(host.budget,pol.max_total or host.budget):raise c.Rejected("Group exceeds the owner's current authorized budget")
        return result
def import_cart(uid,gid):
    with store.txn(True) as cn:
        g=allowed(cn,gid,uid,True)
        if g["closed"]:raise c.Rejected("Group was already imported")
        rows=cn.execute("SELECT * FROM group_items WHERE group_id=?",(gid,)).fetchall()
        if not rows:raise c.Rejected("Group is empty")
        _,host=store.user(cn,uid);pol=c.policy_from(cn,uid)
        # Preserve the owner's existing private cart and validate merged quantities.
        for row in rows:
            _,guest=store.user(cn,row["user_id"]);d=cat.DISHES[row["dish_id"]]
            if not safe(d,guest,host,pol):raise c.Rejected("A group item is no longer compatible with the current profiles")
            old=cn.execute("SELECT quantity FROM cart WHERE user_id=? AND dish_id=?",(uid,d.id)).fetchone()
            n=row["quantity"]+(old["quantity"] if old else 0)
            if n>100:raise c.Rejected("Merged quantity limit exceeded")
            cn.execute("INSERT INTO cart VALUES(?,?,?) ON CONFLICT(user_id,dish_id) DO UPDATE SET quantity=excluded.quantity",(uid,d.id,n))
        cart=c.cart_from(cn,uid,True)
        store.invalidate(cn,uid)
        cn.execute("UPDATE groups SET closed=1 WHERE id=?",(gid,))
        return c.cart_from(cn,uid)
