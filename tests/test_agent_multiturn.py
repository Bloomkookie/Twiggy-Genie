import unittest,httpx,json
BASE="http://127.0.0.1:8000"
class AgentTurns(unittest.TestCase):
    def setUp(self):
        self.h=httpx.Client(base_url=BASE,timeout=30,trust_env=False)
        self.token=self.h.post("/api/eval/token",json={"city":"Bengaluru","diet":"veg","allergens":["peanut"],"budget":1000}).json()["token"]
        self.h.headers["Authorization"]="Bearer "+self.token
    def tearDown(self):self.h.close()
    def chat(self,text):
        r=self.h.post("/api/chat",json={"message":text});r.raise_for_status()
        return [json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")]
    def test_quantity_confirm(self):
        self.assertEqual(self.chat("yes")[-1]["outcome"],"clarify")
        self.assertEqual(self.chat("make it two")[-1]["outcome"],"clarify")
        self.assertEqual(self.chat("spicy vegetarian dosa")[-1]["outcome"],"preview")
        events=self.chat("make it two")
        self.assertEqual(events[-1]["outcome"],"preview")
        self.assertEqual(self.h.get("/api/cart").json()["items"][0]["quantity"],2)
        events=self.chat("yes")
        self.assertEqual(events[-1]["outcome"],"placed")
        self.assertEqual(self.chat("yes")[-1]["outcome"],"clarify")
    def test_signup_login(self):
        import secrets
        email=secrets.token_hex(8)+"@example.test"
        r=self.h.post("/api/signup",json={"email":email,"password":"testing-strong-pass","city":"Pune","diet":"jain","address":"Demo Street","budget":500})
        self.assertEqual(r.status_code,200)
        r=self.h.post("/api/login",json={"email":email,"password":"testing-strong-pass"})
        self.assertEqual(r.status_code,200)
        r=self.h.get("/api/profile",headers={"Authorization":"Bearer "+r.json()["token"]})
        self.assertEqual(r.json()["diet"],"jain")
        self.assertEqual(self.h.post("/api/login",json={"email":email,"password":"wrong"}).status_code,401)
