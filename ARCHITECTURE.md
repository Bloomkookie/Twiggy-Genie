# Twiggy Genie architecture

## Trust boundaries

```mermaid
flowchart TD
  U[Web user] --> W[Static web app]
  W --> A[Genie SSE endpoint]
  A --> P[Intent interpreter: optional LLM or local parser]
  P --> O[Deterministic orchestrator]
  O --> M[Official MCP SDK client]
  X[External MCP client] --> H[/mcp Streamable HTTP/]
  M --> H
  H --> T[Bearer verifier and typed tools]
  T --> C[Commerce service]
  R[REST API] --> C
  C --> D[(SQLite transactions)]
  C --> K[Validated read-only catalogue]
  D --> S[Order-status simulator]
```

The agent does not call the commerce service directly; it uses the actual MCP
HTTP transport. REST routes and MCP tools share the service. This keeps
validation consistent. All user IDs come from verified bearer tokens, never
from a tool's input. Passwords use salted scrypt; tokens are random and only
their SHA-256 digests are persisted. Token lifetime is seven days.

## Data and ETA

The original dataset IDs and rows are preserved in data/. The runtime validates
JSON using Pydantic and builds a restaurant-to-menu index. Raw descriptions
are never in the tool result models. Eight descriptions have unusual text.
Store users, cart lines, confirmations, order snapshots and conversation state
in SQLite with foreign keys and transactions. A single SQLite instance with
persistent disk is appropriate for the small demo; use PostgreSQL and migrations
for multi-instance deployment. Dataset availability is authoritative (is_open).

ETA = prep_minutes + max(3, ceil(1.2 × Haversine_km / 25 km/h × 60)).
Coordinates may be supplied in a profile; otherwise use the city centre.
No geocoder or traffic provider is configured, so this is an estimate rather
than an address-specific driving route. Multiple-item cart ETA is the maximum
of the estimates. No delivery fees or taxes were supplied; totals are sum of
price × quantity, in INR.

## Confirmation state machine

- Any cart write increments a version and invalidates previous tokens.
- Preview checks current diet, allergens, city, open flag and budget again.
- A random 256-bit token is generated, hashed at rest, bound to user, cart
  version, total and expiry (five minutes), and returned by preview.
- Genie accepts a standalone affirmative message only after saving a preview.
  It cannot execute place_order merely because the interpreter requests it.
- place_order checks and consumes the token in a BEGIN IMMEDIATE transaction;
  concurrent attempts cannot both place the order.
- Above ₹2,000 or above the default budget, the first placement attempt returns
  a new stage-two token, not an order. A second explicit approval is required
  in Genie. An external MCP client is responsible for showing the preview and
  obtaining human approval; the server guarantees the token sequence, not
  independent proof that a person clicked yes.
- Profile changes clear the cart and invalidate approval. The optional override
  input is for explicitly requested higher spend; over-budget orders require
  a second confirmation. Since v0.3, untrusted MCP clients cannot grant their
  own override: the explicit user budget/quote is authorized by Genie separately.

## Agent decisions

Safe deterministic orchestration controls tool order, constraints and consent.
An optional OpenAI-compatible Gemini function extracts structured intent; the local parser
provides offline fallback. User selection constraints are sent to search and
profile constraints are enforced again on every mutation and placement.
Genie asks if a vague request lacks useful preferences or an edit has no
target; it refuses or asks to relax only non-safety constraints when no exact
match exists. It never substitutes unavailable catalogue IDs. It currently
supports one-dish quantity changes and swaps; more complex carts need an explicit
target. The optional LLM is not entrusted with executing placement.

## Simulator

Order snapshots persist independently of the cart. The status is derived from
elapsed time (12 seconds per state in this accelerated demo): PLACED, ACCEPTED,
PREPARING, OUT_FOR_DELIVERY, DELIVERED. Cancels are allowed before preparation.
SSE pushes status transitions to the browser, which updates the tracking panel
and transcript.

## Production gaps / next iteration

- Set HTTPS and trusted host/origin settings, host publicly, configure a real
  LLM, run the real-client evals on that public URL. The SDK bearer handshake
  works with supplied tokens; automatic OAuth sign-in/discovery is not implemented.
- Test token endpoint is intentionally open for competition tests; add abuse
  limits, observability, token revocation, hardened session storage, proper
  address geocoding, migration strategy and backups before real-world use.
- External MCP callers can use valid preview IDs without proving human consent;
  this is the required token contract, not payment authorization.
- No real payments, restaurants, couriers or allergy cross-contamination data.
  "No listed allergens" cannot guarantee actual allergen-free preparation.
- Expand live multi-language model testing and semantic clarification.

## v0.2 changes

A cart-level policy table binds additional diet, listed allergens, max_total
and max_eta to a user. Every cart mutation and final placement validates it.
A requested spending cap is distinct from the authorized budget grant (v0.3).
Any total above the profile budget or ₹2,000 triggers staged consent.
Clear-cart and profile updates reset the temporary policy (not saved profile).
The policy may become stricter even if an attempted add fails; user may clear
and begin again. Both external MCP clients and Genie share this enforcement.

The intent module uses a Gemini function declaration with bounded scalar
preferences and locally validates output. Deterministic explicit parsing takes
precedence; a model cannot infer an increased budget or explicit quantity.
No bearer ID, raw descriptions, delivery address or confirmation IDs go to the
LLM. User-approved option proposals are stored with the cart version and must
be explicitly selected in a separate turn. Stale proposals are rejected. A
process-level per-user lock serializes chat turns; database transactions still
prevent concurrent confirmation replay even from external clients.

For group orders, random invite secrets are hashed at rest. Group membership
is independent of each account token. Guest edits are limited to their own
group line; both guest and host profile constraints are checked. Host can
import exactly once, atomically, into an ordinary cart (existing cart retained
and revalidated); a fresh preview is mandatory. Group members never see the
host's address or private cart. Invites expire after 24 hours for new joins.

Usual-item memory is derived from the user's own non-cancelled order snapshots
and rechecked against current profile and temporary policy. Recommendation
timing uses Asia/Kolkata; no external weather feed. Profile coordinates can be
provided directly or, using the web UI, after a voluntary geolocation request.
Actual address geocoding and traffic simulation remain outside scope.

LLM usage metrics report actual response token counts when successful; cost
uses configured provider rates, and remains unknown without rates. The local
benchmark uses no model key. Render's default model is configurable and
the live provider call has not yet been made.

Rate limits on login/signup/eval-token/chat are process-local and deliberately
generous for evaluation. Remaining risks include an open eval endpoint subject to abuse,
browser-local bearer token storage, and external-client user approval not
independently attested beyond the required confirmation sequence.

## v0.3 safety and verification additions

- Separate request caps from spending grants: MCP tool arguments alone cannot
  elevate the default profile spending authority. The trusted Genie orchestration
  grants a bounded cart-session limit only for an explicit budget statement or
  acceptance of a quoted option. This is a control-plane operation, not an MCP
  tool exposed to arbitrary assistants. Final two-stage confirmation remains
  mandatory for high totals and over-profile carts. Text is not cryptographic
  evidence of a human; external clients must obtain human consent.
- Ambiguous edits store the operation, matching cart item IDs and cart version.
  A subsequent numbered or named selection edits that exact item. Stale choices
  fail without mutation, empty cart quantity requests retain context, and
  unrelated tracking revokes pending placement consent.
- The independent benchmark verifies original catalogue fields, exact requested
  category/quantity, selected quotes, order snapshots and actual persisted orders.
  Provider response success is distinct from a validated Gemini tool invocation.
- The accelerated CI-only simulator clock (`TWIGGY_STAGE_SECONDS=2`) verifies
  the SSE lifecycle with no production change (default 12 seconds per stage).
  Speech tests stub the browser APIs; actual hardware needs a manual live test.
