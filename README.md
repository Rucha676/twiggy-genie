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

Call preview and show the returned cart. Place only after the human confirms; pass `{"confirmation_id":"<returned ID>"}`. Above ₹2,000 the first place call consumes the first ID and returns RECONFIRM_REQUIRED; display the warning and wait for a new explicit confirmation before submitting the second ID. Direct MCP bearer clients can submit IDs themselves; the server cannot independently verify their human's consent. Do not expose the placement tool to a Genie model until genuine consent is recorded.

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
