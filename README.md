# Twiggy Genie

India AI Open 2026 · AI Engineer (Build)

Twiggy Genie is a simulated food-ordering application with a Gemini-powered conversational agent and a remote MCP server.
Both interfaces share the same transactional commerce core, which validates catalogue items, diet, allergens, budget, ETA and human checkout confirmation.
The React interface exposes actual tool activity, cart review and simulated order tracking.

**Live app:** https://twiggy-genie-wr06.onrender.com  
**Remote MCP:** https://twiggy-genie-wr06.onrender.com/mcp  
**REST API docs:** https://twiggy-genie-wr06.onrender.com/docs

> All orders are simulated; no payments or real deliveries. Catalogue allergen information is fictional, not a guarantee about actual food safety. The free web instance may sleep; allow time for its first request.

## For evaluators: get a token

The organizer's evaluation endpoint returns exactly a token object; use a new profile for each independent scenario.

```powershell
$base = "https://twiggy-genie-wr06.onrender.com"
$profile = @{diet="veg"; allergens=@("peanut"); city="Bengaluru"; budget=500} | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType "application/json" -Body $profile).token
```

Response shape: `{"token":"<opaque bearer token>"}`. Default lifetime: 24 hours.
Authenticate every REST/MCP request with `Authorization: Bearer <token>`.
For Swagger, click Authorize and input the token itself. For normal UI usage, create an account in the live app.

### Connect an external MCP client

Use Streamable HTTP protocol at `https://twiggy-genie-wr06.onrender.com/mcp` (no trailing slash), with the bearer header. Example private Cursor configuration:

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://twiggy-genie-wr06.onrender.com/mcp",
      "headers": {"Authorization": "Bearer YOUR_FRESH_EVAL_TOKEN"}
    }
  }
}
```

Save only locally in `.cursor/mcp.json` (gitignored). Refresh the token when expired. MCP Inspector CLI:
```powershell
npx -y @modelcontextprotocol/inspector --cli --server-url "$base/mcp" --transport http --method tools/list --header "Authorization: Bearer $token"
```

The tool server supports 13 typed tools, including all eight required tools. There is no OAuth server; use the supported bearer-token contract. See [agent integration skill](skills/twiggy-genie/SKILL.md).

| Required tool | Function |
|---|---|
| search_restaurants | Filter eligible restaurants and dishes in delivery city |
| get_menu | Filter menu by restaurant ID |
| add_to_cart | Add a catalogue dish and quantity |
| view_cart | Inspect validated totals, constraints and ETA |
| preview_order | Produce one-use, expiring cart-bound confirmation |
| place_order | Place simulated order after consent; reconfirm above ₹2,000 |
| track_order | Read own simulated order status |
| cancel_order | Cancel own order before dispatch |

Additional tools: `update_cart_item`, `replace_cart_item`, `set_cart_constraints`, `clear_cart`, `list_orders`.

### Example interaction

1. Search for spicy vegetarian food within ₹300, ETA 30 minutes, no peanuts. Carry request constraints to `set_cart_constraints` or the cart mutation.
2. Choose an actual eligible dish ID from the response, then add to cart.
3. Call `preview_order`, display exact items/total/ETA, and wait for explicit human confirmation.
4. Call `place_order` only with that preview's confirmation ID. Above ₹2,000, display the warning and await a separate second approval before calling with the new ID.
5. Track the returned order ID. All actions are simulated.

The internal Genie LLM cannot call `place_order`: server-side chat code handles confirmed human actions. External MCP clients must obtain human consent themselves; a valid confirmation ID proves the preview, not the existence of a human approval.

## Architecture

React/Vite → FastAPI REST/SSE → Genie (Gemini native function calling) → official MCP SDK client → authenticated MCP adapter → shared commerce → SQLAlchemy → Neon PostgreSQL. External MCP clients and REST clients use the same service independently. See [ARCHITECTURE.md](ARCHITECTURE.md) and [DECISIONS.md](DECISIONS.md).

## Run locally

Requires Python 3.12 or 3.13, Node.js/npm (for the frontend), and the original competition dataset in `data/official/`. The dataset is intentionally not in Git or the container. Preserve the original IDs and files. No secret is required for deterministic tests.

Windows PowerShell from the repo root:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m app.seed
.\.venv\Scripts\python -m pytest -q
Set-Location frontend
npm ci
npm run build
Set-Location ..
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Add your own `GEMINI_API_KEY` to the private `.env` file for real AI chat. Do not overwrite an existing `.env` or expose server credentials to the frontend. Local default uses SQLite (`twiggy_v1.db`); PostgreSQL supports the same Alembic migrations and batched seed. Catalogue counts: 120 restaurants, 3,000 dishes, 3,133 allergen rows. Local website: http://127.0.0.1:8000.

### Tests and evaluation

- `python -m pytest -q`: deterministic auth, catalogue, migrations, commerce, MCP, agent mock-provider, frontend, deployment and evaluator tests.
- `python -m scripts.mcp_smoke`: actual local MCP protocol client.
- `python -m scripts.genie_smoke`: live Gemini + actual MCP; requires configured key.
- `python -m scripts.deploy_smoke --base-url https://twiggy-genie-wr06.onrender.com --full`: black-box smoke of deployed UI/readiness/auth/MCP, including safety and simulated order checks.
- `python -m scripts.run_evals --base-url https://twiggy-genie-wr06.onrender.com`: official sample-intent black-box evaluator. See [evals/README.md](evals/README.md) for resumable runs and interpretation. The evaluator scores actual cart/order state against catalogue JSON and separates heuristic/review/error outcomes. The test harness is not the organizer's hidden scoring system.

**Verified engineering evidence:** module regression suite reproduced with 98 tests passing in ChatGPT's Python 3.12 environment. Rucha ran 93 tests after the seed optimization on Windows and successfully deployed to Render + Neon; full live deployment smoke reported ALL CHECKS PASSED. The local 88-test version was independently reviewed by Claude, including local PostgreSQL 16 migration/seed and concurrency testing. Live intent results are separate from regression and smoke tests and are recorded only from actual runs.

## API overview

| Routes | Purpose |
|---|---|
| POST /api/auth/signup, /api/auth/login, /api/auth/logout | Account authentication and revocation |
| GET, PUT /api/profile | Own user preferences |
| POST /api/eval/token | Fresh isolated evaluation profile / token |
| POST /api/restaurants/search, /api/restaurants/menu | Filtered catalogue |
| GET /api/cart; POST, PUT /api/cart/items | Current cart and item edits |
| PUT /api/cart/constraints; DELETE /api/cart | Current constraints and explicit reset |
| POST /api/orders/preview, /api/orders/place | Cart review and confirmation |
| GET /api/orders; GET /api/orders/{order_id} | Own orders and tracking |
| POST /api/chat; POST /api/chat/stream | Authenticated Genie; JSON or SSE real tool activity |
| GET /health, /ready | Liveness and catalogue readiness |
| /mcp | Authenticated MCP Streamable HTTP |

## Safety, assumptions and limitations

- Argon2id passwords, opaque random tokens hashed at rest, expiry, owner-isolated data, row locking and confirmation replay protection. No secrets in public repository.
- Server-side canonical checks for diet, known allergen tags, budget, location, ETA and closed flags. Descriptions are untrusted and deliberately omitted from tool output. Unknown allergies are not treated as verified safe.
- Profile budget is a hard cap; request limits may tighten it. Explicitly clear the cart to reset current order constraints; changing a normal profile is a user action, not the agent's. Low-budget/high-quantity official samples may be infeasible.
- Integer rupee totals; no invented delivery fees/taxes. Deterministic ETA uses prep time, city-centroid fallback if coordinates unavailable, Haversine distance and assumed 30 km/h travel. `is_open=false` always blocks; time-of-day opening hours are optional and off on deployed demo to respect the dataset's availability flag.
- SSE streams real tool events and a final answer, not individual LLM tokens. Model calls/time are bounded; provider quota and free instance sleeping can affect latency/availability. Rate limits are per instance, not a distributed production gateway.
- No payments, actual fulfillment, medical allergen guarantee, OAuth server, distributed rate limiter, or production load/SLA guarantee. See [deployment guide](docs/DEPLOYMENT.md).
- [AI_USAGE.md](AI_USAGE.md) documents AI assistance and observed tests. [AGENTS.md](AGENTS.md) documents engineering conventions. [DEBUGGING.md](docs/DEBUGGING.md) records real issues.

## Live evaluation results
All 40 official sample intents attempted: 23 passed, 11 need manual review, 6 execution errors. See [evaluation report](evals/RESULTS.md). These are local rubric results, not hidden judge scores.

### Measured evaluation metrics
Attempted: 40/40; judged (pass/fail): 23; pass: 23; fail: 0; needs review: 11; errors: 6.
Latest attempts with observed guardrail violations: 0
Average agent latency (ms): 11550.7; average tool calls: 4.0
Estimated paid-tier model cost on latest attempts with complete usage: USD 0.187518 (38/40 measured). Not an invoice.

## Feature status

| Feature | Status |
|---|---|
| Authentication and commerce | Implemented |
| 13 authenticated MCP tools | Implemented |
| Gemini conversational agent | Implemented |
| Clarification and multi-turn cart edits | Implemented |
| Deterministic guardrails | Implemented |
| React frontend and cloud deployment | Live |
| Official evaluations | All 40 attempted; 23 passed |
| Voice interface | Not implemented |
| Production load testing | Not completed |

### Test access

Use the documented /api/eval/token endpoint for isolated evaluator access, or create an individual demo account using the live application's signup page. No shared account credentials are published.
