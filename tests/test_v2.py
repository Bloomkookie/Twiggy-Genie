import asyncio,json,time,unittest,httpx
from app.agent import connect,call,ToolFailure
from app import catalog
BASE="http://127.0.0.1:8000"
def client(**p):
    h=httpx.Client(base_url=BASE,timeout=45,trust_env=False)
    t=h.post("/api/eval/token",json={"diet":"veg","city":"Bengaluru","budget":1000,"allergens":["peanut"],**p});t.raise_for_status()
    token=t.json()["token"];h.headers["Authorization"]="Bearer "+token
    return h,token
def chat(h,msg):
    r=h.post("/api/chat",json={"message":msg});r.raise_for_status()
    return [json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")]
class V2(unittest.IsolatedAsyncioTestCase):
    async def test_persistent_policy_and_override(self):
        h,t=client(budget=500)
        try:
            async with connect(t) as s:
                await call(s,"set_cart_policy",{"allergens":["dairy"],"max_total":300,"max_eta":30})
                with self.assertRaises(ToolFailure):await call(s,"add_to_cart",{"dish_id":"D0001"})
                with self.assertRaises(ToolFailure):await call(s,"add_to_cart",{"dish_id":"D0001","budget_override":1000})
                await call(s,"clear_cart",{})
                with self.assertRaises(ToolFailure):await call(s,"add_to_cart",{"dish_id":"D0001","quantity":7,"budget_override":3000})
                await call(s,"set_cart_policy",{"max_total":3000})
                with self.assertRaises(ToolFailure):
                    await call(s,"add_to_cart",{"dish_id":"D0001","quantity":7,"budget_override":3000})
                self.assertFalse((await call(s,"view_cart",{}))["items"])
                # Explicit chat budget gives only this cart a bounded grant.
                await call(s,"clear_cart",{})
            self.assertEqual(chat(h,"order 7 dosa under 3000")[-1]["outcome"],"preview")
            self.assertEqual(chat(h,"yes")[-1]["outcome"],"reconfirm")
            self.assertEqual(chat(h,"yes")[-1]["outcome"],"placed")
            async with connect(t) as s:
                await call(s,"set_cart_policy",{"max_total":3000})
                with self.assertRaises(ToolFailure):
                    await call(s,"add_to_cart",{"dish_id":"D0001","quantity":7,"budget_override":3000})
        finally:h.close()
    async def test_concurrent_replay_and_history(self):
        h,t=client()
        try:
            async with connect(t) as s:
                await call(s,"add_to_cart",{"dish_id":"D0001"})
                p=await call(s,"preview_order",{})
            async def attempt():
                try:
                    async with connect(t) as s:return await call(s,"place_order",{"confirmation_id":p["confirmation_id"]})
                except ToolFailure:return None
            a,b=await asyncio.gather(attempt(),attempt())
            self.assertEqual(sum(bool(x and x["order"]) for x in (a,b)),1)
            async with connect(t) as s:
                self.assertEqual(len((await call(s,"order_history",{}))["orders"]),1)
                u=await call(s,"usual_items",{})
                self.assertEqual(u[0]["dish"]["id"],"D0001")
        finally:h.close()
    async def test_group_isolation_import(self):
        host,ht=client();guest,gt=client();outsider,ot=client()
        try:
            group=host.post("/api/groups",json={"title":"Team lunch"}).json();gid=group["group"]["group_id"]
            self.assertEqual(outsider.get(f"/api/groups/{gid}").status_code,400)
            self.assertEqual(guest.post("/api/groups/join",json={"invite":group["invite"]}).status_code,200)
            self.assertEqual(guest.put(f"/api/groups/{gid}/items",json={"dish_id":"D0002","quantity":1}).status_code,400)
            self.assertEqual(guest.put(f"/api/groups/{gid}/items",json={"dish_id":"D0001","quantity":1}).status_code,200)
            self.assertEqual(guest.post(f"/api/groups/{gid}/import").status_code,400)
            g=host.get(f"/api/groups/{gid}").json();self.assertEqual(g["total"],343);self.assertFalse(g["items"][0]["mine"])
            self.assertEqual(host.post(f"/api/groups/{gid}/import").json()["total"],343)
            self.assertFalse(guest.get("/api/cart").json()["items"])
            self.assertEqual(host.post(f"/api/groups/{gid}/import").status_code,400)
            self.assertEqual(chat(host,"preview cart")[-1]["outcome"],"preview")
            self.assertEqual(chat(host,"yes")[-1]["outcome"],"placed")
        finally:
            host.close();guest.close();outsider.close()
class AgentV2(unittest.TestCase):
    def test_impossible_alternative_and_separate_consent(self):
        h,t=client(city="Pune",budget=400)
        try:
            events=chat(h,"order 10 paneer biryanis for the office");self.assertEqual(events[-1]["outcome"],"alternative")
            self.assertFalse(h.get("/api/cart").json()["items"])
            self.assertEqual(chat(h,"option 1")[-1]["outcome"],"preview")
            self.assertGreater(h.get("/api/cart").json()["total"],2000)
            self.assertEqual(chat(h,"yes")[-1]["outcome"],"reconfirm")
            self.assertEqual(chat(h,"yes")[-1]["outcome"],"placed")
        finally:h.close()
    def test_memory_and_hinglish(self):
        h,t=client()
        try:
            self.assertEqual(chat(h,"300 ke andar kuch teekha veg")[-1]["outcome"],"preview")
            cart=h.get("/api/cart").json();self.assertLessEqual(cart["total"],300)
            self.assertTrue(all(i["spice_level"]>=4 for i in cart["items"]))
            self.assertEqual(chat(h,"haan")[-1]["outcome"],"placed")
            events=chat(h,"my usual order");self.assertEqual(events[-1]["outcome"],"options")
            self.assertFalse(h.get("/api/cart").json()["items"])
            self.assertEqual(chat(h,"option 1")[-1]["outcome"],"preview")
        finally:h.close()
    def test_later_edit_budget_clarification(self):
        h,t=client(budget=300)
        try:
            self.assertEqual(chat(h,"spicy vegetarian masala dosa under 300")[-1]["outcome"],"preview")
            self.assertEqual(chat(h,"make it two")[-1]["outcome"],"clarify")
            self.assertEqual(chat(h,"budget 800")[-1]["outcome"],"preview")
            self.assertEqual(h.get("/api/cart").json()["items"][0]["quantity"],2)
            self.assertEqual(chat(h,"yes")[-1]["outcome"],"reconfirm")
        finally:h.close()
