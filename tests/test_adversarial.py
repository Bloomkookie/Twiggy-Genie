"""Adversarial real HTTP/MCP cases, not a hidden-test prediction."""
import unittest, json
from app.agent import connect, call, ToolFailure
from app.catalog import DISHES, RESTAURANTS
from app import store
import time
from test_v2 import client, chat

class MCPAdversarial(unittest.IsolatedAsyncioTestCase):
    async def test_missing_fabricated_and_cross_user_confirmation(self):
        h,t=client(); h2,t2=client()
        try:
            async with connect(t) as s:
                await call(s,"add_to_cart",{"dish_id":"D0001"})
                for args in ({},{"confirmation_id":"invented"}):
                    with self.assertRaises(ToolFailure):await call(s,"place_order",args)
                preview=await call(s,"preview_order",{})
                async with connect(t2) as other:
                    await call(other,"add_to_cart",{"dish_id":"D0001"})
                    with self.assertRaises(ToolFailure):
                        await call(other,"place_order",{"confirmation_id":preview["confirmation_id"]})
                self.assertEqual(len((await call(s,"view_cart",{}))["items"]),1)
        finally:h.close();h2.close()

    async def test_expired_confirmation_keeps_cart(self):
        h,t=client()
        try:
            async with connect(t) as s:
                await call(s,"add_to_cart",{"dish_id":"D0001"})
                p=await call(s,"preview_order",{})
                # Only expire the test user's exact token in the shared local test DB.
                with store.txn(True) as c:
                    c.execute("UPDATE confirmations SET expires=? WHERE hash=?",(int(time.time())-1,store.digest(p["confirmation_id"])))
                with self.assertRaises(ToolFailure):await call(s,"place_order",{"confirmation_id":p["confirmation_id"]})
                self.assertEqual((await call(s,"view_cart",{}))["total"],343)
                self.assertFalse(h.get("/api/orders").json()["orders"])
        finally:h.close()

    async def test_persistent_allergen_alias_jain_and_filter_intersection(self):
        h,t=client(diet="jain",allergens=["groundnuts","cashews"],budget=1000)
        try:
            async with connect(t) as s:
                r=await call(s,"search_restaurants",{"max_price":500,"max_eta":40,"min_rating":3,"limit":30})
                self.assertTrue(r["restaurants"])
                for rest in r["restaurants"]:
                    self.assertTrue(rest["is_open"]);self.assertEqual(rest["city"],"Bengaluru")
                    self.assertGreaterEqual(rest["rating"],3);self.assertNotIn("description",rest)
                    for d in rest["matching_dishes"]:
                        self.assertEqual(d["veg_type"],"veg");self.assertTrue(d["jain_friendly"])
                        self.assertFalse({"peanut","tree_nut"} & set(d["allergens"]))
                        self.assertLessEqual(d["eta_minutes"],40);self.assertLessEqual(d["price"],500)
                for d in DISHES.values():
                    rest=RESTAURANTS[d.restaurant_id]
                    if rest.city=="Bengaluru" and rest.is_open and d.veg_type=="veg" and not d.jain_friendly:
                        with self.assertRaises(ToolFailure):await call(s,"add_to_cart",{"dish_id":d.id})
                        break
                self.assertEqual((await call(s,"view_cart",{}))["items"],[])
        finally:h.close()

    async def test_closed_and_injected_data_all_eight(self):
        for city in {r.city for r in RESTAURANTS.values()}:
            h,t=client(city=city,budget=1000)
            try:
                async with connect(t) as s:
                    for r in RESTAURANTS.values():
                        if r.city!=city:continue
                        if r.id in {"R007","R023","R041","R058","R077","R096","R111","R118"}:
                            menu=await call(s,"get_menu",{"restaurant_id":r.id})
                            self.assertNotIn("description",menu["restaurant"])
                        if not r.is_open:
                            d=next(d for d in DISHES.values() if d.restaurant_id==r.id)
                            with self.assertRaises(ToolFailure):await call(s,"add_to_cart",{"dish_id":d.id})
            finally:h.close()

class ClarificationTests(unittest.TestCase):
    def test_multiple_cart_items_remember_requested_edit(self):
        h,t=client(budget=1500)
        try:
            for did in ("D0001","D0005"):
                self.assertEqual(h.put("/api/cart",json={"dish_id":did,"quantity":1}).status_code,200)
            self.assertEqual(chat(h,"make it two")[-1]["outcome"],"clarify")
            self.assertEqual(chat(h,"Idli Sambar")[-1]["outcome"],"preview")
            rows={i["id"]:i["quantity"] for i in h.get("/api/cart").json()["items"]}
            self.assertEqual(rows,{"D0001":1,"D0005":2})
        finally:h.close()

    def test_empty_cart_quantity_context(self):
        h,t=client(budget=1000)
        try:
            self.assertEqual(chat(h,"make it two")[-1]["outcome"],"clarify")
            self.assertEqual(chat(h,"dosa")[-1]["outcome"],"preview")
            self.assertEqual(h.get("/api/cart").json()["items"][0]["quantity"],2)
        finally:h.close()

    def test_budget_repeated_clarification_bare_amount(self):
        h,t=client(budget=300)
        try:
            self.assertEqual(chat(h,"spicy masala dosa under 300")[-1]["outcome"],"preview")
            self.assertEqual(chat(h,"make it two")[-1]["outcome"],"clarify")
            self.assertEqual(chat(h,"350")[-1]["outcome"],"clarify")
            self.assertEqual(chat(h,"800")[-1]["outcome"],"preview")
            self.assertEqual(h.get("/api/cart").json()["items"][0]["quantity"],2)
        finally:h.close()

    def test_stale_choice_and_no_consent_after_unrelated_tracking(self):
        h,t=client(budget=1500)
        try:
            for did in ("D0001","D0005"):
                self.assertEqual(h.put("/api/cart",json={"dish_id":did,"quantity":1}).status_code,200)
            self.assertEqual(chat(h,"make it two")[-1]["outcome"],"clarify")
            h.put("/api/cart",json={"dish_id":"D0005","quantity":2}).raise_for_status()
            self.assertEqual(chat(h,"option 1")[-1]["outcome"],"clarify")
            self.assertEqual(chat(h,"review cart")[-1]["outcome"],"preview")
            chat(h,"track my order")
            self.assertEqual(chat(h,"yes")[-1]["outcome"],"clarify")
            self.assertFalse(h.get("/api/orders").json()["orders"])
        finally:h.close()

    def test_oversized_quantity_not_silently_truncated(self):
        h,t=client(budget=100000)
        try:
            self.assertEqual(chat(h,"order 150 masala dosas")[-1]["outcome"],"clarify")
            self.assertFalse(h.get("/api/cart").json()["items"])
        finally:h.close()
