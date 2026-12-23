# Twiggy Genie ✦

**Order food from any MCP-capable AI assistant.** Twiggy Genie is a FastAPI
commerce service, authenticated official-MCP-SDK server and a web-based food
agent. It is built using the competition catalogue (120 restaurants, 3,000
dishes, six cities, original IDs).

## Current status (v0.3)

Public repository: https://github.com/Bloomkookie/Twiggy-Genie (created 23 Dec 2026).
Local integration (26 passing tests) and browser CI are reproducible. **A live Render deployment and
a real Gemini call are not yet verified**; see DEPLOYMENT.md for the remaining
owner-side setup and public verification.

## Quick start (Mac or Linux)

**One-command Mac setup:** from the extracted project folder or a Git clone:

```bash
bash start-mac.command
```

Keep the Terminal window open and wait until Uvicorn reports that startup
is complete, then visit http://127.0.0.1:8000. If port 8000 is busy, run
`PORT=8001 bash start-mac.command` and open http://127.0.0.1:8001 instead.
This creates a virtual environment, installs dependencies, and sets the
matching internal MCP address. An LLM key is not required for local use.


```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 for Genie, /docs for REST API documentation.
Sign up, log in, or try a fresh demonstration profile. For example: Bengaluru,
vegetarian, peanut allergy, ₹500 default budget. Try
"order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian".
Then "make it two", "swap for something less spicy", "yes", or "track my order".
Only standalone explicit approval after a cart preview can place a Genie order.

Optional live Gemini (set locally or as a Render secret; do not commit keys):

```bash
export LLM_API_KEY="YOUR_PRIVATE_KEY"
export LLM_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai"
export LLM_MODEL="gemini-3.5-flash-lite"
```

Gemini returns structured intent via a function declaration. The deterministic
orchestrator invokes the official MCP client; the model does **not** have
unrestricted mutation authority. The local language parser works without a key.
Provider failures fall back safely and are reported in evaluation usage events.

## MCP endpoint and test token

Streamable HTTP: `http://127.0.0.1:8000/mcp`. Obtain a fresh token:

```bash
curl -s http://127.0.0.1:8000/api/eval/token \
 -H 'Content-Type: application/json' \
 -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Use `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, paste the
endpoint, and add header `Authorization: Bearer <token>`. The real MCP SDK
client is also the client Genie uses. Run `get_menu` (R001),
`add_to_cart` (D0001, ₹343), `preview_order`, then `place_order` with the
returned confirmation ID only after the user reviews. Explicitly confirm
again if the first placement result requires reconfirmation.

Eight mandatory tools: search_restaurants, get_menu, add_to_cart, view_cart,
preview_order, place_order, track_order, cancel_order. Extra tools:
edit_cart, get_cart_policy, set_cart_policy, clear_cart, order_history,
usual_items. All have typed schemas. The server accepts supplied bearer tokens;
automatic interactive OAuth sign-in is not implemented. An external MCP client
cannot grant itself spending above the default profile budget by using
`set_cart_policy` plus `budget_override`. Higher spending must be explicitly
approved in Genie chat (or the user may update their own profile budget).
The server-side grant resets on clear, placement or profile edit. The final
high-value checkout still requires two confirmation IDs. MCP bearer callers
must surface previews and obtain human consent; a confirmation ID alone cannot
cryptographically prove a human pressed yes.

## User experience

- Streaming chat with real tool traces, live cart and SSE order tracking.
- Cart constraints persist in commerce code, not just language-model context:
  extra allergies, diet, hard budget and ETA prevent unsafe later edits.
- Specific unavailable requests get clearly labelled real alternatives.
  Choosing an alternative builds a preview, not an order.
- Quantity changes, named removals, swaps, budget negotiation and stale-choice
  rejection. Ambiguous multi-item edits retain the action and cart version; bare
  budget responses work only within a pending budget question.
- Past-order recommendations (excluding cancelled orders, revalidated today).
- Group draft orders: create invite, friends sign in and join with a separate
  secret link, add dishes that pass their own and host's dietary restrictions.
  Only the owner can import once into a private cart and separately confirm.
- Hinglish parser examples: "300 ke andar kuch teekha veg", "haan".
- Time-of-day recommendations according to IST.
- Browser speech recognition and text-to-speech. Voice input requires a supported
  browser and permission; output is opt-in. No audio is auto-submitted.
  **Test voice** in Genie's chat header opens a dedicated device check: say the
  sample phrase, verify the transcript, play a test phrase, and confirm that
  you personally heard it. Copy the report for manual verification. No test
  recording/transcript is sent to Twiggy's server; the browser may use its own
  speech service. CI exercises this UI with stubbed speech APIs and is not
  evidence of a real microphone or speaker test.
- Optional coordinates in profile or user-consented browser geolocation for
  distance-based ETA; without coordinates, city-centre approximation is labelled.

## Evaluation

With server running in another terminal:

```bash
python evals/dataset_audit.py
python -m unittest discover -s tests -v
python evals/run_evals.py
```

The script uses the actual HTTP chat and real MCP tool calls. It preserves the
strict original-task metric; it does NOT count a substitute for an unavailable
exact dish as a success. The separate recovery metric simulates user selecting a
displayed alternative, then verifies preview/confirmation and order snapshot.
Historical baselines are retained in evals/baseline-v0.1.json and
evals/baseline-v0.2.json; current results are in evals/results.json.
The v0.3 evaluator independently checks original catalogue records, availability,
requested cuisine/dish/quantity, totals, selected alternatives, actual order
snapshots and persisted orders. No substitutes count as exact matches. Latency includes all necessary follow-up turns, so v0.2
does more work per intent. An additional test negotiates a changed budget
explicitly, not as a hidden improvement to the original benchmark.

| Metric | v0.1 | v0.2 local | v0.3 local |
|---|---:|---:|---:|
| Supplied intents | 40 | 40 | 40 |
| Exact task success | 34/40 (85%) | 34/40 (85%) | 34/40 (85%) |
| Additional user-approved alternatives | Not measured | 5 | 5 |
| Resolved including simulated alternatives | 34/40 | 39/40 (97.5%) | 39/40 (97.5%) |
| Observed constraint violations | 0 | 0 | 0 |
| Avg. MCP tool calls | 3.4 | 6.55 | 6.55 |
| Avg. end-to-end latency | 105.28 ms | 307.15 ms | 306.38 ms |
| Local LLM cost | $0 | $0 | $0 |
| Integration/parser tests | 7/7 | 16/16 | 26/26 |
| Safe handling | Not measured | 40/40 | 40/40 |


### What we learned from failures

| Intent | Original blocker | Agent improvement |
|---|---|---|
| 5 | No paneer biryani in open Pune menus | Offers a paneer dish quote for 10; separate selection + two order approvals when above ₹2,000 |
| 6 | "Spice House 7" not in catalogue | Offers actual restaurant alternatives; R007's injected description is never exposed |
| 15, 29 | Chicken biryani unavailable in Delhi/Pune | Offers compatible chicken alternatives, same requested quantity |
| 20 | No suitable Mumbai dessert under ₹150 | Offers a clearly labelled non-dessert alternative |
| 34 | No safe dessert in Hyderabad at ₹150; cheapest compatible alternative is ₹184 | Asks about changing budget, no cart mutation; separate test approves ₹200 and substitute |

The optional live LLM path is covered by a mocked provider-response test,
not a real Gemini call. Run `python evals/probe_gemini.py --base-url https://YOUR_RENDER_HOST`
after deployment: it fails unless a valid provider function call AND positive
token usage are observed. The evaluator separately reports valid function
calls and fallbacks, and unknown costs as null rather than free. Re-run the
benchmark against Render with the server-side API key. Evals never claim
hidden-test success. All catalog allergens are *listed* allergens, not a
real-world cross-contamination guarantee.

## Deployment

See DEPLOYMENT.md. Render Blueprint and Dockerfile provided, SQLite file
mounted at /data, API key configured as secret, host/port automatically derived
from Render. The public repo exists. The public web service, real Gemini key, and
persistent disk still require live verification. The previous Chromium smoke
test passed; the expanded CI browser test exercises all SSE stages, a shared
draft with two isolated browser sessions, responsive cart navigation, and
stubbed speech API wiring (not actual microphone/speaker hardware). No real
payment or delivery services.

## Engineering notes

ARCHITECTURE.md describes the trust model, data, confirmation protocol and
remaining tradeoffs. CI runs the real backend and tests. The open eval endpoint
has a generous per-IP local rate limit to allow automated tests; login, signup,
and chat have similar rate limits. In-memory limits and user conversation lock
assume one instance. SQLite transactions remain the concurrency boundary.

### Code map
- app/models.py: Pydantic contracts
- app/catalog.py: allowlisted catalogue, compatibility, Haversine ETA
- app/store.py: scrypt auth and persistent relational tables
- app/commerce.py: data integrity, cart, confirmation policy, simulator
- app/mcp_server.py: official authenticated Streamable HTTP server
- app/intent.py: typed Gemini function + local language fallback
- app/agent.py: stateful orchestrator + official MCP client
- app/groups.py: invitation membership and transactional shared drafts
- app/main.py: REST, SSE, UI and MCP routing
- static/: responsive web frontend
- tests/: integration and parser tests
- evals/: full dataset benchmark, audit and v0.1 baseline
