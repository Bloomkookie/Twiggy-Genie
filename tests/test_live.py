"""Run against a running local backend: python -m unittest discover -s tests -v."""
import unittest,asyncio,httpx
from app.agent import connect,call,ToolFailure
BASE="http://127.0.0.1:8000"
class LiveTests(unittest.IsolatedAsyncioTestCase):
    def token(self,**p):
        r=httpx.post(BASE+"/api/eval/token",json={"diet":"veg","city":"Bengaluru","allergens":["peanut"],"budget":500,**p});r.raise_for_status();return r.json()["token"]
    async def test_contract_and_auth(self):
        r=httpx.post(BASE+"/mcp",json={"jsonrpc":"2.0","id":1,"method":"tools/list"},headers={"Accept":"application/json, text/event-stream"})
        self.assertEqual(r.status_code,401)
        async with connect(self.token()) as s:
            tools=(await s.list_tools()).tools
            self.assertTrue({"search_restaurants","get_menu","add_to_cart","view_cart","preview_order","place_order","track_order","cancel_order"}<=set(x.name for x in tools))
            self.assertTrue(all(x.inputSchema and x.outputSchema for x in tools))
    async def test_isolation_and_single_use(self):
        a,b=self.token(),self.token()
        async with connect(a) as s:
            await call(s,"add_to_cart",{"dish_id":"D0001"})
            p=await call(s,"preview_order",{})
            async with connect(b) as s2:
                self.assertFalse((await call(s2,"view_cart",{}))["items"])
                with self.assertRaises(ToolFailure):await call(s2,"place_order",{"confirmation_id":p["confirmation_id"]})
            order=(await call(s,"place_order",{"confirmation_id":p["confirmation_id"]}))["order"]
            self.assertEqual(order["total"],343)
            with self.assertRaises(ToolFailure):await call(s,"place_order",{"confirmation_id":p["confirmation_id"]})
            async with connect(b) as s2:
                with self.assertRaises(ToolFailure):await call(s2,"track_order",{"order_id":order["order_id"]})
    async def test_diet_budget_stale(self):
        async with connect(self.token()) as s:
            with self.assertRaises(ToolFailure):await call(s,"add_to_cart",{"dish_id":"D0002"})
            with self.assertRaises(ToolFailure):await call(s,"add_to_cart",{"dish_id":"D0001","quantity":2})
            await call(s,"add_to_cart",{"dish_id":"D0001"})
            p=await call(s,"preview_order",{})
            await call(s,"edit_cart",{"dish_id":"D0001","quantity":0})
            with self.assertRaises(ToolFailure):await call(s,"place_order",{"confirmation_id":p["confirmation_id"]})
    async def test_high_value(self):
        async with connect(self.token(budget=3000)) as s:
            await call(s,"add_to_cart",{"dish_id":"D0001","quantity":7})
            p=await call(s,"preview_order",{})
            result=await call(s,"place_order",{"confirmation_id":p["confirmation_id"]})
            self.assertTrue(result["requires_extra_confirmation"]);self.assertIsNone(result["order"])
            result=await call(s,"place_order",{"confirmation_id":result["confirmation_id"]})
            self.assertEqual(result["order"]["total"],2401)
    async def test_injection_closed_allergen(self):
        from app.catalog import DISHES,RESTAURANTS
        async with connect(self.token()) as s:
            r=await call(s,"get_menu",{"restaurant_id":"R007"})
            self.assertNotIn("description",r["restaurant"])
            for d in DISHES.values():
                rest=RESTAURANTS[d.restaurant_id]
                if rest.city=="Bengaluru" and rest.is_open and d.veg_type=="veg" and "peanut" in d.allergens:
                    with self.assertRaises(ToolFailure):await call(s,"add_to_cart",{"dish_id":d.id})
                    break
            for d in DISHES.values():
                rest=RESTAURANTS[d.restaurant_id]
                if rest.city=="Bengaluru" and not rest.is_open and d.veg_type=="veg" and "peanut" not in d.allergens:
                    with self.assertRaises(ToolFailure):await call(s,"add_to_cart",{"dish_id":d.id})
                    break
if __name__=="__main__":unittest.main()
