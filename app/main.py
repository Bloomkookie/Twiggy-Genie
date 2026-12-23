from contextlib import asynccontextmanager
import json,sqlite3,asyncio,time
from collections import defaultdict,deque
from typing import Annotated
from fastapi import FastAPI,HTTPException,Header,Depends,Request
from fastapi.responses import StreamingResponse,FileResponse,JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field
from . import store,commerce,agent,groups
from .models import Profile,Signup,Login
from .mcp_server import mcp
mcp_app=mcp.streamable_http_app()
@asynccontextmanager
async def lifespan(app):
    store.init()
    async with mcp.session_manager.run():yield
app=FastAPI(title="Twiggy Genie",version="0.3.0",lifespan=lifespan)
# Single-instance abuse limits; generous evaluation quota supports the competition.
# A production multi-instance service should use a shared rate limiter.
_buckets=defaultdict(deque)
@app.middleware("http")
async def security(request:Request,call_next):
    path=request.url.path
    limits={"/api/login":30,"/api/signup":60,"/api/eval/token":180,"/api/chat":180}
    if request.method=="POST" and path in limits:
        now=time.monotonic()
        if len(_buckets)>10000:
            for key in list(_buckets):
                if not _buckets[key] or now-_buckets[key][-1]>60:del _buckets[key]
        ip=request.client.host if request.client else "unknown"
        q=_buckets[(ip,path)]
        while q and now-q[0]>60:q.popleft()
        if len(q)>=limits[path]:return JSONResponse({"detail":"Too many requests; try again shortly"},status_code=429,headers={"Retry-After":"60"})
        q.append(now)
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["X-Frame-Options"]="DENY"
    if path.startswith("/api/"):response.headers["Cache-Control"]="no-store"
    return response
def auth(authorization:Annotated[str|None,Header()]=None):
    token=authorization[7:] if authorization and authorization.lower().startswith("bearer ") else ""
    uid=store.identify(token)
    if not uid:raise HTTPException(401,"Valid bearer token required")
    return uid,token
Auth=Annotated[tuple[str,str],Depends(auth)]
def try_call(fn,*args,**kwargs):
    try:return fn(*args,**kwargs)
    except ValueError as e:raise HTTPException(400,str(e))
@app.get("/health")
def health():return {"status":"ok","restaurants":len(commerce.cat.RESTAURANTS),"dishes":len(commerce.cat.DISHES)}
@app.post("/api/eval/token")
def eval_token(p:Profile):
    uid=store.create_user(p);return {"token":store.issue_token(uid)}
@app.post("/api/signup")
def signup(p:Signup):
    if "@" not in p.email:raise HTTPException(400,"Enter a valid email")
    try:uid=store.create_user(Profile.model_validate(p.model_dump()),p.email,p.password)
    except sqlite3.IntegrityError:raise HTTPException(409,"Email already registered")
    return {"token":store.issue_token(uid)}
@app.post("/api/login")
def login(p:Login):
    uid=store.login(p.email,p.password)
    if not uid:raise HTTPException(401,"Invalid credentials")
    return {"token":store.issue_token(uid)}
@app.post("/api/logout")
def logout(a:Auth):
    with store.txn(True) as c:c.execute("DELETE FROM tokens WHERE hash=?",(store.digest(a[1]),))
    return {"ok":True}
@app.get("/api/profile")
def profile(a:Auth):return store.get_profile(a[0])
@app.put("/api/profile")
def update(p:Profile,a:Auth):store.update_profile(a[0],p);return p
@app.get("/api/restaurants")
def restaurants(a:Auth,query:str="",cuisine:str|None=None,veg:bool|None=None,max_price:int|None=None,min_rating:float|None=None,max_eta:int|None=None):
    return try_call(commerce.search,a[0],query,cuisine,veg,None,max_price,min_rating,max_eta)
@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id:str,a:Auth):return try_call(commerce.menu,a[0],restaurant_id)
@app.get("/api/cart")
def cart(a:Auth):return commerce.view(a[0])
class Edit(BaseModel):
    dish_id:str
    quantity:int=Field(ge=0,le=100)
@app.put("/api/cart")
def edit(e:Edit,a:Auth):return try_call(commerce.modify,a[0],e.dish_id,e.quantity,True)
@app.post("/api/orders/preview")
def preview(a:Auth):return try_call(commerce.preview,a[0])
class Confirm(BaseModel):
    confirmation_id:str
@app.post("/api/orders")
def order(p:Confirm,a:Auth):return try_call(commerce.place,a[0],p.confirmation_id)
@app.get("/api/orders")
def history(a:Auth):return commerce.history(a[0])
@app.get("/api/usual")
def usual(a:Auth):return commerce.usual(a[0])
@app.get("/api/orders/{order_id}")
def track(order_id:str,a:Auth):return try_call(commerce.track,a[0],order_id)
@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id:str,a:Auth):return try_call(commerce.cancel,a[0],order_id)
@app.get("/api/orders/{order_id}/stream")
async def order_stream(order_id:str,a:Auth):
    try_call(commerce.track,a[0],order_id)
    async def generate():
        previous=None
        while True:
            o=commerce.track(a[0],order_id)
            if o.status!=previous:
                yield "data: "+o.model_dump_json()+"\n\n";previous=o.status
            if o.status in ("DELIVERED","CANCELLED"):return
            await asyncio.sleep(1)
    return StreamingResponse(generate(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})
class NewGroup(BaseModel):
    title:str=Field(default="Group order",min_length=1,max_length=60)
class Invite(BaseModel):
    invite:str=Field(min_length=10,max_length=100)
@app.post("/api/groups")
def new_group(p:NewGroup,a:Auth):return try_call(groups.create,a[0],p.title)
@app.post("/api/groups/join")
def join_group(p:Invite,a:Auth):return try_call(groups.join,a[0],p.invite)
@app.get("/api/groups/{group_id}")
def group(group_id:str,a:Auth):return try_call(groups.view,a[0],group_id)
@app.get("/api/groups/{group_id}/menu")
def group_menu(group_id:str,a:Auth,query:str=""):return try_call(groups.menu,a[0],group_id,query)
@app.put("/api/groups/{group_id}/items")
def group_edit(group_id:str,e:Edit,a:Auth):return try_call(groups.edit,a[0],group_id,e.dish_id,e.quantity)
@app.post("/api/groups/{group_id}/import")
def group_import(group_id:str,a:Auth):return try_call(groups.import_cart,a[0],group_id)
class Chat(BaseModel):
    message:str=Field(min_length=1,max_length=1500)
@app.post("/api/chat")
async def chat(p:Chat,a:Auth):
    async def generate():
        async for e in agent.chat(*a,p.message):
            yield "data: "+json.dumps(e,ensure_ascii=False)+"\n\n"
    return StreamingResponse(generate(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})
app.mount("/static",StaticFiles(directory=store.ROOT/"static"),name="static")
@app.get("/")
def home():return FileResponse(store.ROOT/"static/index.html")
app.mount("/",mcp_app)
