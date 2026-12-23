# Twiggy Genie

India AI Open 2026 — AI Engineer (Build). Fictional food-ordering service.

**Current milestone:** Module 3, catalogue, authentication, commerce and authenticated MCP Streamable HTTP. Genie agent, frontend, official LLM evaluation and public deployment are not implemented yet.

## Local setup (Windows PowerShell)

Prerequisites: Python 3.13 (user's local environment), Git; approved competition dataset supplied by the organizer. Place all six original files under `data/official/`; this directory is ignored by Git. Keep their original IDs and contents. Files are not included in the Module 1 update.

From the existing repository root:

```powershell
.\.venv\Scripts\python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m app.seed
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Do not overwrite an existing .env; use its configured database instead. The example defaults to a fresh database named `twiggy_v1.db`, leaving the earlier `twiggy.db` untouched. If a database already has tables but has no Alembic revision, do not stamp it blindly; use a new database or plan a migration.

Expected catalogue counts after seeding: 120 restaurants, 3,000 dishes, 3,133 allergen associations. Test results should be measured locally, not assumed.

Once the server is running:
- Swagger UI: http://127.0.0.1:8000/docs
- Liveness: http://127.0.0.1:8000/health
- Readiness: http://127.0.0.1:8000/ready (checks database and catalogue counts)

## REST API

| Method | Route | Access |
|---|---|---|
| POST | /api/auth/signup | Email, password and profile, returns token |
| POST | /api/auth/login | Email and password, returns token |
| POST | /api/auth/logout | Bearer token; revokes this session |
| GET | /api/profile | Bearer token |
| PUT | /api/profile | Bearer token; replaces a normal account's own profile |
| POST | /api/eval/token | Organizer's evaluation contract, fresh isolated test account |
| GET | /health | Public |
| GET | /ready | Public |

Evaluation body example:
```json
{"diet":"veg","allergens":["peanuts"],"city":"Pune","budget":500}
```
Response: `{"token":"<opaque bearer token>"}`. In Swagger use Authorize to set the token, without adding the Bearer prefix manually. Never commit or publicly share the actual token.

Signup body example:
```json
{"email":"demo@example.test","password":"Local-demo-pass-42","diet":"veg","allergens":["peanut"],"city":"Pune","budget":500,"address":"Demo address","lat":18.52,"lng":73.85}
```

## PostgreSQL

Set DATABASE_URL in .env to a new empty PostgreSQL database; use the provider's SSL configuration (e.g. `?sslmode=require`). Run the same Alembic and seed commands. A real hosted PostgreSQL connection has not yet been verified. Do not switch to a live database without testing permissions, migrations, seed and backup behavior.

## Security and scope

- Passwords hashed with Argon2id; bearer tokens generated with secure randomness, stored only as hashes, and time-limited.
- Each evaluation request creates a new user, whose profile is immutable. Normal accounts can modify only their own profile.
- Database uniqueness and foreign keys, structured request validation, no raw password/token values in response errors, request IDs, bounded per-process rate limiting.
- Evaluation endpoint is intentionally accessible as specified. It needs deployment-level abuse protection and retention/cleanup planning.
- Authentication alone does not prove ordering consent. Commerce enforces server-side diet, allergens, budget, ETA, restaurant availability, ownership and confirmation state. The future Genie agent must independently wait for explicit human consent before calling place_order.
- Local HTTP is for development only. Use HTTPS in deployment.
- Tests in this milestone are foundation, authentication, migration and commerce/guardrail integration tests, not the official 40 LLM evaluations.

## AI assistance

The initial catalogue module was developed with Claude and locally verified by Rucha. Module 1 was generated with ChatGPT and tested separately in its workspace; Rucha must rerun and inspect it locally before committing. This record describes actual assistance, not claimed student-authored code.


## Commerce API (Module 2)

All endpoints below require an authenticated bearer token. REST and the MCP adapter share the same service functions in `app/commerce.py`.

| Method | Route | Purpose |
|---|---|---|
| POST | /api/restaurants/search | Search by query, cuisine, rating, price, diet, allergens, spice and ETA |
| GET | /api/restaurants/{restaurant_id}/menu | Retrieve eligible menu items |
| POST | /api/restaurants/menu | Retrieve filtered menu with constraints |
| GET | /api/cart | View the cart, totals and current validation issues |
| POST | /api/cart/items | Add quantity of a dish by ID |
| PUT | /api/cart/items | Set exact quantity; zero removes it |
| POST | /api/cart/replace | Atomic dish replacement |
| PUT | /api/cart/constraints | Tighten current order constraints |
| DELETE | /api/cart | Start a new empty cart |
| POST | /api/orders/preview | Produce a five-minute cart-bound confirmation ID |
| POST | /api/orders/place | Consume a valid confirmation ID; returns a second ID for high-value orders |
| GET | /api/orders | Recent orders for authenticated user |
| GET | /api/orders/{order_id} | Track simulated order |
| POST | /api/orders/{order_id}/cancel | Cancel before dispatch |

Example: for an evaluator profile in Bengaluru, use the token endpoint, then pass the bearer token to `POST /api/restaurants/search`:

```json
{"diet":"veg","allergens":["peanuts"],"max_total":300,"max_eta_minutes":30,"min_spice":3}
```

Only select catalogue dish IDs from a suitable result. Carry request-specific constraints into cart mutations (or first set them via the constraints endpoint); search is read-only and does not persist constraints. Example add request:

```json
{"dish_id":"D0005","quantity":1,"max_total":300,"allergens":["peanut"]}
```

The above example dish is vegetarian and costs ₹286, but its ETA depends on location. Add the actual user's requested ETA constraint when applicable.

Call preview and show the returned cart. Place only after the human confirms; pass `{"confirmation_id":"<returned ID>"}`. Above ₹2,000 the first place call consumes the first ID and returns RECONFIRM_REQUIRED; display the warning and wait for a new explicit confirmation before submitting the second ID. Direct MCP bearer clients can submit IDs themselves; the server cannot independently verify their human's consent. Genie does not expose the placement tool to its LLM; server code calls it after genuine consent.

### Commerce business rules / assumptions

- Prices in INR are integer rupees; total is sum of item price × quantity. The dataset does not specify taxes or delivery fees, so none are invented.
- Profile budget is a hard upper bound until the authenticated user changes their normal profile. Explicit per-order max_total can only tighten it. A high-value request that conflicts with profile budget returns a budget conflict and high-value warning without modifying the cart. Evaluation profiles are immutable. This is deliberately conservative; official intent 5 contains a low default budget and a high-quantity request, so the agent should ask about the conflict and not place the order.
- User coordinates are used when supplied; a city-only profile uses the mean restaurant coordinates in that city as a deterministic approximate location. ETA = prep time + ceil(Haversine distance / 30 km/h × 60), with a minimum one minute. Same-restaurant cart ETA uses maximum dish prep time; dataset does not model quantity-dependent preparation or traffic.
- One restaurant per cart; no cross-city deliveries. Invalid/closed/unavailable choices are rejected. The dataset's is_open flag is authoritative; optional ENFORCE_OPEN_HOURS=true also applies IST opening hours (including overnight). Default false follows the organizer's dataset instructions and the existing Module 0 decision.
- Restaurant descriptions are never returned to the agent-facing commerce API. Original data remains unchanged. Catalogue allergen lists were validated during ingestion; no medical guarantee about real foods is implied by this fictional dataset.
- Cart revisions change after successful mutations; confirmation tokens are random and hashed at rest; previews expire after 300 seconds, are single-use, and bind the entire quoted cart and profile. Re-preview invalidates prior previews. Transaction locking serializes mutations for a user; a unique order confirmation digest is a second line of defense against duplicates.
- Status transitions are accelerated for demos: 5/15/35/60 seconds to ACCEPTED/PREPARING/OUT_FOR_DELIVERY/DELIVERED. The simulator recalculates on tracking/list/cancel; no real delivery occurs. Cancellation is allowed before dispatch.
- Local rate limiter is not a distributed production security control. Expired token/confirmation cleanup and realistic live PostgreSQL concurrency/load tests remain deployment follow-ups.



## Remote MCP server (Module 3)

The endpoint is exactly `/mcp` (Streamable HTTP, official Python SDK 1.29.0, stateless JSON responses). Authenticate **every** protocol request with `Authorization: Bearer <token>`. No OAuth authorization server is implemented: the competition's evaluator token contract and direct configured bearer headers are the supported flow.

For local testing, install updated dependencies and start the API from the project root:
```powershell
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, run the real SDK network smoke test:
```powershell
.\.venv\Scripts\python -m scripts.mcp_smoke
```
The smoke script creates an isolated evaluator profile, verifies unauthorized access, initializes an actual MCP ClientSession over HTTP, discovers tools, checks an allergen trap, places a designated simulated test order, verifies tracking and rejects confirmation replay. It never prints the bearer token or confirmation secret. It does not use an LLM.

### Manual connection with an MCP client

While the backend is running, get a fresh test token in a separate PowerShell terminal:
```powershell
$profile = @{diet="veg"; allergens=@("peanuts"); city="Bengaluru"; budget=500} | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType "application/json" -Body $profile).token
```
Use endpoint `http://127.0.0.1:8000/mcp` with Streamable HTTP and set the Authorization header to `Bearer <token>`. The token expires after the configured 24 hours by default. Never commit it, paste it publicly, or store it in the project README. The MCP Inspector CLI (requires Node.js/npm) can discover tools:
```powershell
npx -y @modelcontextprotocol/inspector --cli --server-url http://127.0.0.1:8000/mcp --transport http --method tools/list --header "Authorization: Bearer $token"
```
Or use MCP Inspector's UI and configure its HTTP transport and Authorization header, or configure a private remote MCP entry in Cursor.

### MCP tool reference

| Tool | Primary arguments | Result |
|---|---|---|
| search_restaurants | query, cuisine, city, diet, allergens, max_price, max_total, min_rating, max_eta_minutes, min_spice, max_spice, limit | Matching restaurants and dishes |
| get_menu | restaurant_id, optional constraints | Eligible dishes and restaurant status |
| add_to_cart | dish_id, quantity, optional constraints | Updated CartOut |
| view_cart | none | CartOut |
| preview_order | none | Cart, expiry, confirmation_id, reconfirmation flag |
| place_order | confirmation_id | PLACED with order or RECONFIRM_REQUIRED with second ID |
| track_order | order_id | OrderOut |
| cancel_order | order_id | OrderOut |
| update_cart_item | dish_id, quantity (0 removes) | CartOut |
| replace_cart_item | old_dish_id, new_dish_id, optional quantity | CartOut |
| set_cart_constraints | diet, allergens, max_total, max_eta_minutes | CartOut |
| clear_cart | none | CartOut |
| list_orders | none | Recent orders |

All tools have discoverable SDK JSON input and output schemas. Error responses are marked as MCP errors with machine-readable code and context. The agent must explicitly persist request constraints via set_cart_constraints or add_to_cart, not only search. The server checks auth before initialize and tool discovery, then again during each tool execution. The server is stateless at the transport level: all persistent cart/order state is in the database. Tokens cannot choose another user by passing a user ID.

### Deployment notes
Set MCP_ALLOWED_HOSTS in the service environment to the actual public hostname(s), without schemes or paths. If a browser-based MCP client sends an Origin header, set MCP_ALLOWED_ORIGINS to its actual trusted origin(s); avoid blanket wildcards. The SDK's DNS rebinding protection remains enabled. Use HTTPS at the deployment edge. Do not expose the server with a raw public HTTP URL outside local development.

The SDK mounts /mcp at the final root route. Register future REST/UI routes before that fallback mount (or mount the MCP-specific ASGI dispatcher explicitly).

A valid confirmation ID proves a valid recent cart preview, not actual human agreement. External clients must obtain consent; Genie will enforce explicit confirmation independently of the LLM. All live catalogue and transactional checks remain in shared commerce code.

### Module 3 measured verification
Linux/Python 3.12.16: 76 passed, 3 warnings, 34.88 seconds. MCP Python client tested through real local TCP transport. MCP Inspector CLI 2.20.0 independently discovered 13 tools and successfully called view_cart. See MODULE3_TEST_RESULTS.md. These are engineering tests, not the official 40 LLM evaluations.

## Genie conversational agent (Module 4)

Genie uses Gemini's native function-calling API to plan, and the official MCP SDK client to discover and execute the **same authenticated /mcp tools**. The internal HTTP protocol runs through ASGI transport rather than requiring a public self-call. The external MCP endpoint remains independently usable.

### Local setup (Windows PowerShell)

1. Obtain a Gemini key from https://aistudio.google.com/apikey. Free-tier capacity and eligibility depend on the project and model. Do not enable billing unless you intend to pay.
2. Open the existing private `.env` in the project root (do not overwrite your database settings). Add:
   ```dotenv
   GEMINI_API_KEY=YOUR_REAL_KEY
   GEMINI_MODEL=gemini-3.5-flash-lite
   ```
   The public `.env.example` has an empty key. Never send/commit the key or use it in browser JavaScript.
3. From the project root:
   ```powershell
   .\.venv\Scripts\python -m alembic upgrade head
   .\.venv\Scripts\python -m pytest -q
   .\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
4. In a second terminal:
   ```powershell
   .\.venv\Scripts\python -m scripts.genie_smoke
   ```
   The live smoke test uses a synthetic evaluator profile and requests a recommendation, not an order. A passing result demonstrates a real provider response and successful actual MCP search, not the official forty-intent evaluation. Unit/integration tests do not require a real API key. If the smoke test reports LLM_QUOTA, LLM_AUTH or LLM_MODEL, check AI Studio quota, key/project and model availability instead of repeatedly retrying. Do not confuse a configured key with guaranteed free-tier access.

### Authenticated chat API

| Method | Route | Purpose |
|---|---|---|
| GET | /api/chat | Current user's bounded history and pending preview |
| POST | /api/chat | Send a message, receive JSON reply, actual MCP trace, metrics and pending consent |
| POST | /api/chat/stream | Same turn, via SSE events: session, tool_start, tool_result, final (or error) |

All use Authorization: Bearer. First send `{"message":"Recommend spicy vegetarian food under 300"}`. The response has a session_id; include it on subsequent turns. History is persisted per user (last 20 messages); current cart and orders are always authoritative in the shared commerce database. Stream events report completed real tool actions, not generated reasoning or simulated progress. The final reply arrives as a complete text event, not per-token provider streaming.

If checkout is requested, a verified preview returns pending_confirmation with an opaque **public reference** id, stage, cart, and expires_at. A UI can submit:
```json
{"session_id":"<session_id>","action":"confirm","confirmation_ref":"<pending_confirmation.id>"}
```
Use action decline to reject. Alternatively, submit a new separate message "yes" with session_id. The server intercepts exact affirmative messages; text containing modifications cannot place an order. For totals above ₹2,000 the first confirmation returns a fresh pending_confirmation with stage 2; the user must explicitly confirm again. A stale reference or changed cart fails closed. The final order is generated only from actual MCP placement result. Pending secrets never appear in model messages, UI responses, or traces. The LLM does not get the placement function declaration. A separate authenticated client can still use external /mcp place_order as documented, so the external human-consent contract remains its responsibility.

### Agent operation and privacy

- Native function schemas are discovered through MCP, with a model-callable allowlist. Model requests for unknown/forbidden tools cannot execute. Original Gemini function-call parts (including thought signatures and IDs) are preserved within the current turn for provider protocol correctness. Thought text/signatures are not included in public replies or history.
- Six model calls, fourteen MCP calls and an approximately 110-second overall turn limit bound cost/latency; there are no automatic mutation retries. Provider errors are sanitized and visible. If a request fails after cart edits, inspect cart and recent orders before retrying. Per-process rate limiting is not a distributed quota service.
- Metrics report tool duration, end-to-end elapsed time, model calls and provider-reported input/output/thinking token counts. estimated_paid_usd is an approximate comparison at the documented Gemini 3.5 Flash-Lite paid rate ($0.30 input / $2.50 output incl. thinking per 1M, checked Dec 24 2026); it is not an actual bill. Missing provider usage is marked via usage_reported_calls; other models have no price estimate.
- The model sees the user's chat text, a bounded recent history, diet, city, budget, allergens, and relevant tool results. The application does not send account passwords, bearer credentials, checkout capabilities, email, address or coordinates in profile context. Users should not type personal information into chat; Gemini free-tier data handling is subject to its own terms. This is a simulated food-ordering system, not a medical allergy guarantee or real purchase platform.
- Additional common text restrictions are extracted conservatively and persisted through MCP. More complex requests are interpreted by the LLM and checked by the commerce service; arbitrary natural language is not formally verified. The database lease blocks overlapping chatbot turns for one user; external REST/MCP cart changes remain protected by cart revisions/fingerprints. Short-lived raw pending capabilities are server-only in the DB (the underlying commerce proofs are hashed); secure database access is required. The single active conversation per user is a deliberate MVP choice.
- Official dataset remains unchanged. Live provider behavior and all 40 official intents must be evaluated separately. Provider configuration: https://ai.google.dev/gemini-api/docs/pricing and https://ai.google.dev/gemini-api/docs/function-calling.

## Twiggy Genie web application (Module 5)

The React/Vite application provides real signup and login, profile preferences, restaurant search and menu browsing, cart edits, simulated checkout, Genie chat with live server-sent MCP activity, and order tracking/cancellation. It uses existing authenticated backend routes. No API key is bundled in frontend code.

### Start locally

Node.js is required (Vite 8 requires Node 20.19+ within the 20.x line, or 22.12+). Check `node -v` and `npm -v`. Use the supported current LTS if your version is older.

PowerShell, from the repository root (keep your existing private .env and database):

```powershell
cd frontend
npm.cmd ci
npm.cmd run build
cd ..
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 in a web browser. Register a local account, pick the actual supported city, set dietary/allergen preferences, search menus or ask Genie. Confirm every simulated order explicitly. Orders above ₹2,000 need a second explicit confirmation. The public MCP endpoint remains exactly /mcp; /docs and /ready are unchanged. No new database migration is needed for Module 5.

The built app and API are served from the same origin. For frontend hot reload during development, keep the API running on port 8000, then run `npm.cmd run dev` in frontend/ and open the Vite port it prints (normally 5173); the configured proxy forwards API calls. For normal demo and deployment use the production build and FastAPI origin, not the Vite development server.

### Verification

The browser uses POST /api/chat/stream and parses real SSE tool_start, tool_result and final events. The MCP activity panel contains actual tool names, status, durations, and reported usage, not hidden chain-of-thought. The agent's visible message is only available at the final event. Orders are polled every 8 seconds while the orders page is open. A verified order preview is displayed before any place action; manual checkout uses REST, Genie checkout uses the chat confirmation reference. Both share commerce rules and server-side consent stages.

Browser smoke (optional developer check; actual backend and MCP, scripted model provider, no API key or real purchase):

```powershell
.\.venv\Scripts\python -m pip install playwright
.\.venv\Scripts\python -m playwright install chromium
.\.venv\Scripts\python -m scripts.frontend_smoke
```

For the live Gemini provider, separately run the Module 4 smoke and try a real Genie message via the UI. Do not publish the personal .env, data/official, local database, node_modules, or frontend/dist. Build outputs are reproducible using package-lock.json. The illustrative photo is AI-generated editorial art, not a photo of any official dataset dish or restaurant.

### Boundaries

Authentication uses the existing short-lived opaque bearer; the UI stores it in sessionStorage (tab-scoped, readable by trusted frontend JS rather than an HttpOnly cookie). The production index has a restrictive same-origin Content Security Policy. No provider key is sent to the browser. Production HTTPS, a dedicated audit of browser/session security, distributed limiting and external deployment checks are later work. The app is simulated only, and allergy data is fictional. The UI has been checked with desktop and mobile Chromium; broad cross-browser and formal accessibility audits remain pending.
