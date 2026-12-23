"""Verify the deployed Gemini function actually ran; a fallback is a failed probe.
No provider key is accepted by this script; the server must have its secret set.
"""
import argparse, json, httpx
from run_evals import chat

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--base-url",default="http://127.0.0.1:8000")
    args=parser.parse_args()
    with httpx.Client(base_url=args.base_url,timeout=45,trust_env=False) as c:
        r=c.post("/api/eval/token",json={"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500})
        r.raise_for_status()
        events=chat(c,r.json()["token"],"Find something spicy under 300 without peanuts that arrives in 30 minutes")
    usage=[e for e in events if e["type"]=="usage"]
    result={"provider_function_verified":any(e.get("llm_function_valid") for e in usage),
            "usage":usage,"outcome":next((e.get("outcome") for e in reversed(events) if e["type"]=="reply"),None)}
    print(json.dumps(result,indent=2))
    if not result["provider_function_verified"]:raise SystemExit("FAIL: Gemini did not return a validated function call.")
    if not any(e.get("tokens",0)>0 for e in usage):raise SystemExit("FAIL: Missing provider token usage.")
    if result["outcome"] not in ("preview","options"):raise SystemExit("FAIL: Provider response did not reach a valid recommendation.")
if __name__=="__main__":main()
