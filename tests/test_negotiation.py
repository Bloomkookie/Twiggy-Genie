"""The original ₹150 dessert constraint is not changed without explicit consent."""
import unittest
from test_v2 import client,chat
class Negotiation(unittest.TestCase):
    def test_hyderabad_impossible_price(self):
        h,t=client(city="Hyderabad",diet="veg",allergens=["tree_nut"],budget=500)
        try:
            reply=chat(h,"a dessert under 150")[-1]
            self.assertEqual(reply["outcome"],"clarify")
            self.assertFalse(h.get("/api/cart").json()["items"])
            e=chat(h,"budget 200")
            self.assertEqual(e[-1]["outcome"],"alternative")
            self.assertFalse(h.get("/api/cart").json()["items"])
            self.assertEqual(chat(h,"option 1")[-1]["outcome"],"preview")
            cart=h.get("/api/cart").json()
            self.assertLessEqual(cart["total"],200)
            self.assertTrue(all("tree_nut" not in d["allergens"] for d in cart["items"]))
            self.assertEqual(chat(h,"yes")[-1]["outcome"],"placed")
        finally:h.close()
