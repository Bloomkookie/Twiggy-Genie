# Twiggy Genie ✦

A food-ordering MCP server and web assistant for the India AI Open Round 2
challenge. This first working build is deliberately small enough to understand
and explain in a walkthrough. It uses the supplied dataset, not a mock menu.

## Quick start on macOS

Install Python 3.12 and Git. If needed: `brew install python@3.12 git`.

```bash
cd twiggy-genie
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 for Genie, /docs for REST API documentation.
Sign up, log in, or choose Try demo (fresh evaluation profile). Enter an address,
diet, listed allergens and budget. Try "order something spicy under 300 that
arrives in 30 minutes, no peanuts, I am vegetarian" with a Bengaluru veg profile.
Genie streams tool traces, shows the cart, and waits for yes.

For optional LLM intent extraction, export these shell variables before starting
the server (use your own key; do not commit it):

```bash
export LLM_API_KEY="YOUR_KEY"
export LLM_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai"
export LLM_MODEL="gemini-2.5-flash"
```

Without a key, the local parser runs. If the LLM request fails it falls back locally.
It is not a full unconstrained LLM tool-calling loop. The orchestrator calls
real MCP tools and retains control of confirmation.

## Real MCP connection

Remote transport: Streamable HTTP. Endpoint: `http://127.0.0.1:8000/mcp`.
Get a fresh test token:

```bash
curl -s http://127.0.0.1:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Run the MCP Inspector using `npx @modelcontextprotocol/inspector`. Select
Streamable HTTP, enter the endpoint URL and add header
`Authorization: Bearer <token>`. This server supports bearer tokens issued
by the REST API; it does not implement an interactive OAuth login flow.
List tools, call get_menu with restaurant_id R001, add_to_cart with dish_id
D0001, preview_order, and place_order with the confirmation_id. D0001 costs ₹343.
Confirm explicitly in the client; never approve by default.

Tools: search_restaurants, get_menu, add_to_cart, view_cart, preview_order,
place_order, track_order, cancel_order, and optional edit_cart. All nine
have SDK-generated typed input and output schemas.

## Evals and tests

In a second terminal (server must be running):

```bash
source .venv/bin/activate
python evals/dataset_audit.py
python -m unittest discover -s tests -v
python evals/run_evals.py
```

The evaluator creates a fresh token for every intent, sends the actual chat
request, inspects cart contents and consent state, and sends a separate yes for
successful previews. The agent reaches the commerce service over MCP HTTP.
Results are in evals/results.json. Evaluation measures task success, safety
violations, tool calls, wall-clock end-to-end latency and LLM usage/cost.
Cost is zero for the offline parser, unknown for the optional LLM until provider
usage pricing is configured. Safe refusals are **not** counted as successes for
positive ordering tasks.

### Measured local results

| Metric | Result |
|---|---:|
| Sample intents | 40 |
| Successful tasks | 34 (85.0%) |
| Constraint violations observed | 0 |
| Average tool calls | 3.4 |
| Average end-to-end latency | 105.28 ms |
| LLM cost (local parser) | $0.00 |
| Live integration tests | 7 passed |

Failures: intent 5 requests paneer biryani in Pune; intent 6 names Spice House 7,
which does not exist in the data; intents 15 and 29 request chicken biryani in
Delhi/Pune, which is unavailable in open menus; intents 20 and 34 ask for
tree-nut-free desserts under ₹150 in Mumbai/Hyderabad, where no compatible
dessert matches. These cases need clarification or a user-approved alternative,
not invented items. No hidden-test results are claimed.

## Deployment

A Dockerfile is included. On a container hosting provider, deploy the repository,
mount persistent storage (e.g. /data), set `TWIGGY_DB=/data/twiggy.sqlite`,
`PORT=8000`, `MCP_INTERNAL_URL=http://127.0.0.1:8000/mcp`,
`PUBLIC_BASE_URL=https://YOUR_HOST`,
`MCP_ALLOWED_HOSTS=127.0.0.1:*,localhost:*,YOUR_HOST`, and
`MCP_ALLOWED_ORIGINS=https://YOUR_HOST`. If the platform supplies a different
PORT, match the internal URL to it. Set LLM credentials as secrets.
Use one instance with SQLite persistent disk. Review deployment security before
making public; in particular, rate-limit the open evaluation-token endpoint.
Do not commit database files or API keys.

## Status and gaps

Working local vertical slice: signup/login, profile, commerce search/menu/cart,
authenticated Streamable HTTP MCP, confirmation and replay protection, web chat
streaming tool events, simulated order tracking, browser voice input when
supported. Voice output, shared group orders and weather suggestions are not
implemented. Language interpreter uses a local parser by default; LLM path
requires a key and remote testing. See ARCHITECTURE.md for safety tradeoffs,
current limits, and ETA assumptions.

Public GitHub repository and public deployment are not yet configured. The
original competition dataset is included; confirm the contest permits public
redistribution before pushing the data. If not, keep data outside the public
repo and load it at deployment from the authorized archive.

## Files
- app/catalog.py: typed original catalogue, diet compatibility, distance/ETA
- app/store.py: SQLite users, sessions, confirmation and order persistence
- app/commerce.py: transaction-safe commerce and policy
- app/mcp_server.py: official MCP SDK tool contracts
- app/agent.py: interpreter plus MCP client orchestration
- app/main.py: REST, SSE chat, tracking, static web, MCP mount
- static/: web client
- tests/: real-MCP integration tests
- evals/: reproducible benchmark and dataset audit

## Development verification

The local Python and MCP integration suite passed seven tests; JavaScript syntax
was checked with Node. Browser rendering and the full visual UI flow have not
been browser-tested because the available Chromium executable was incomplete.
Do not describe this as a deployed or submission-ready build.
