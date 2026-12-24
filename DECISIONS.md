# Decisions and data notes
- JSON is the canonical source; CSV is only checked for consistency. Fixtures are checksummed.
- Spice level is 0-5 in the data (dataset README says 1-5).
- Intent 6 names "Spice House 7". No such restaurant: R007 is "Dosa Junction 7"; Spice Houses are R064 and R094. Data and expectations are left unchanged. The agent must say it cannot find the name and ask, never silently substitute.
- `is_open=false` always blocks ordering. Clock-hours enforcement is opt-in (default off), pending organizer confirmation.
- Restaurant descriptions are stored as given, and will not be returned by tools or sent to the LLM.
- Profile allergens use the dataset's singular names. The API must map known plurals and reject unknown values.

## Module 1 — accounts and database
- One shared SQLAlchemy session boundary; use PostgreSQL for deployment and SQLite for local work. Migration snapshots are separate from ORM models.
- Module 1 defaults to a fresh `twiggy_v1.db`; the previous `twiggy.db` from Module 0 remains untouched.
- Opaque random 256-bit bearer tokens: only SHA-256 digests and expiration timestamps are stored. Logout revokes the presented token, not all sessions.
- Passwords use Argon2id. User identity comes from the validated token; profile endpoints do not accept a user ID.
- Evaluation profiles are fresh, isolated and immutable, cannot log in via password, and expire at the token level. Their database rows remain until a future cleanup policy is implemented.
- Profile allergens normalize known aliases (including peanuts to peanut) and reject unsupported terms. A missing budget means no profile-level default; explicitly requested ordering constraints will be implemented in the commerce module.
- Address text and coordinates are distinct; city-only evaluator profiles have no inferred coordinates yet. ETA fallback policy belongs in the commerce module.
- Rate limiting is bounded and per process; shared edge rate limiting, HTTPS, cleanup, and load testing are required before real production use. Public eval endpoint remains enabled for judges.
- Official fixtures remain local and unchanged; keep them out of public Git until redistribution is authorized.

## Module 2 — commerce and deterministic guardrails
- Shared typed commerce service is independent of HTTP transport; REST adapter calls it directly, and MCP will use the same services.
- Single-restaurant carts keyed by authenticated user, stable catalogue IDs, cart revision and persistent tightening of order-specific constraints. Zero quantity removes an item; atomic replacement avoids intermediate cart corruption.
- Profile budget is enforced as a hard cap, not automatically overridden by an agent. A rejected high-value cart returns projected_total and requires_reconfirmation so the user can be asked about the conflict. Organizer intent 5 contains conflicting constraints; no special-cased answers.
- Use Haversine, 30 km/h assumed mean delivery speed, city catalogue centroid when missing coordinates, and maximum prep minutes for a cart. No invented taxes or delivery charges.
- Ingested is_open flag controls availability; optional clock-hours enforcement stays off by default per earlier decision.
- Catalogue descriptions remain stored but are omitted from tool-facing response models (defense-in-depth). Allergy/diet/budget/ETA validation executes independently of LLM prompts.
- Preview generates opaque five-minute, one-use proof bound to cart revision and a hash of its full snapshot plus profile. Every placement revalidates. Above ₹2,000 the first proof is consumed and replaced by a second; human consent must still be managed by Genie or external assistant.
- Serialize commerce writes using a per-user database row update inside the transaction. Unique order confirmation digest prevents double insertion. Concurrent SQLite smoke test validates no duplicate order; live PostgreSQL is still untested.
- Order items retain price/diet/allergen snapshots and a simulated time-based state machine. No real transaction/payment.

## Module 3 — MCP
- Official MCP Python SDK pinned to 1.29.0, mounted at exact /mcp; stateless Streamable HTTP with JSON response mode. We chose no session IDs because all mutable user state lives in the database.
- Authenticate every MCP HTTP request including initialization and discovery; re-authenticate per tool execution. Bearer tokens are shared with REST, with no fake OAuth issuer or LLM-supplied user ID.
- SDK host/origin verification enabled; explicit deployment hostname and trusted origin configuration required. Localhost defaults only. Future routes must precede final root mount.
- All eight required tools retain their exact names. Five supplementary tools support safe cart edits, constraint persistence and order references; output fields use shared typed models. Tool errors retain structured business error codes.
- Database operations run in a threadpool; no blocking SQL in the async event loop. Error messages avoid unexpected DB details.
- Confirmation proof is not evidence that a human clicked yes. Agent layer will control when placement is enabled; direct external clients are responsible for human confirmation.

## Module 4 — native LLM tool-calling and consent
- Use Gemini native REST API on top of already-pinned httpx instead of adding a second SDK dependency; preserve full model parts for function response validation. Model configurable through GEMINI_MODEL; default gemini-3.5-flash-lite has a documented free tier, subject to the user's project access and quota.
- Reuse the official MCP SDK client; internal ASGI HTTP avoids public callback networking and preserves MCP serialization, auth and typed tools. No direct commerce-service shortcut for agent actions.
- Never give the model place_order. Intercept exact new human affirmations or UI-confirm action bound to current preview reference. Two distinct confirmations for totals above ₹2,000; stale previews and decline fail closed. A new message consumes/revokes the previous pending state. Keep capability server-side, short-lived. One bounded conversation per user with DB lease to avoid conflicting parallel chat turns.
- Stream actual tool start/completion and a final reply via SSE, not token-level generation. Include measured latency and reported token usage; approximate paid-rate estimate only, not a charge estimate for free-tier users.
- Profile restrictions come from authentication and commerce; common explicit text constraints are added deterministically before tools, semantic intent remains model-driven. Unknown allergies cannot be certified using fictional catalogue data. Prompt guidance does not replace service enforcement.
- Limit calls/time and avoid retries for mutations; do not invent a successful order after an uncertain response. No live provider key used in workspace tests. Validate on the user's machine before deployment and official evaluation.

## Module 5 — real React UI and delivery
- Use pinned React 19 + Vite 8, icon components, authored responsive CSS and one generated, illustrative food photograph. Do not attribute photos to fictional restaurants, invent ratings/prices, or create a proprietary app clone.
- Build into frontend/dist and serve through FastAPI on the same origin. Keep source, lockfile and image in Git; do not commit generated dist/node_modules. Register UI routes before the MCP root mount; serve only fixed built assets and use an index CSP. No extra Python runtime dependencies or DB migrations.
- Keep the established bearer contract and use tab-scoped sessionStorage; logout revokes tokens. This is not an HttpOnly-cookie session. The browser never receives the Gemini key.
- Use real fetch SSE tool events, no fake progress. Live model responses remain full final messages, not token streams. Use server-approved cart reviews, separate human confirmation per high-value stage, no automatic retries on uncertain purchase results. Poll orders only while the Orders view is active.
- Test real Chromium flows against a seeded temporary SQLite backend and actual MCP, injecting a scripted model only in the test script. Live provider verification on the user's machine and official eval still required; don't equate deterministic browser smoke with model accuracy.

## Deployment and M6
- Use Render Docker Free in Singapore + Neon Postgres; seed from the laptop rather than commit organizer data. Free instances can sleep, so verify health before evaluation. No paid resources without approval.
- Bulk seed uses 80-row dialect-specific upserts and scoped allergen synchronization in one transaction; it is repeatable and preserves IDs and existing orders. Actual hosted seed succeeded (120, 3000, 3133).
- Keep official sample evaluation independent of app code. Each case gets a new identity; save every completed attempt. Report conservative pass coverage as well as judged rate, heuristic checks and unverified outcomes. Do not turn ambiguous cases or provider errors into passes. Keep raw evidence local and publish only permission-safe reviewed summary.
- Direct MCP clients obtain human confirmation themselves; internal Genie server controls placement. The high-value sample may conflict with its profile cap; do not bypass the cap to reach checkout.
