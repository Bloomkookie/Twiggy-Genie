import json,os,unittest
from unittest.mock import patch
import httpx
from app.intent import interpret,parse
class IntentTests(unittest.IsolatedAsyncioTestCase):
    async def test_gemini_function_schema_and_guarded_merge(self):
        real=httpx.AsyncClient
        def receiver(request):
            self.assertEqual(request.headers["Authorization"],"Bearer test-secret")
            payload=json.loads(request.content)
            self.assertEqual(payload["tools"][0]["function"]["name"],"propose_food_preferences")
            schema=payload["tools"][0]["function"]["parameters"]
            self.assertEqual(schema["properties"]["max_price"]["type"],"integer")
            return httpx.Response(200,json={"choices":[{"message":{"tool_calls":[{"function":{"name":"propose_food_preferences","arguments":json.dumps({"query":"dosa","max_price":9000,"quantity":10,"allergens":[]})}}]}}],"usage":{"prompt_tokens":100,"completion_tokens":40,"total_tokens":140}})
        def factory(*args,**kwargs):return real(transport=httpx.MockTransport(receiver),*args,**kwargs)
        with patch.dict(os.environ,{"LLM_API_KEY":"test-secret","LLM_INPUT_USD_PER_MILLION":"0.30","LLM_OUTPUT_USD_PER_MILLION":"2.50"}),patch("app.intent.httpx.AsyncClient",factory):
            result,usage=await interpret("something under 300 without peanuts and dairy",{})
        self.assertEqual(result.max_price,300)
        self.assertEqual(result.quantity,1)
        self.assertEqual(set(result.allergens),{"peanut","dairy"})
        self.assertTrue(usage["llm"]);self.assertEqual(usage["tokens"],140)
        self.assertAlmostEqual(usage["cost_usd"],0.00013)
    def test_hinglish_and_nut_alias(self):
        parsed=parse("300 ke andar kuch teekha veg bina nuts")
        self.assertEqual(parsed.max_price,300)
        self.assertEqual(parsed.spice_min,4)
        self.assertEqual(set(parsed.allergens),{"peanut","tree_nut"})
