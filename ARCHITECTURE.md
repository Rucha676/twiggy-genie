# Twiggy Genie — architecture (Module 3)

Current state:
```mermaid
flowchart TD
    REST[FastAPI REST API] --> AUTH[Bearer-token authentication]
    AUTH --> CORE[Shared typed commerce service]
    CORE --> VALID[Deterministic constraint validation]
    VALID --> TX[SQLAlchemy transactions]
    TX --> DB[(SQLite local / PostgreSQL planned)]
    MCP[MCP Streamable HTTP adapter /mcp] --> AUTH
    GENIE[Planned Genie web agent] -.-> MCP
```

- `app/dataset.py` validates the immutable official catalogue; `app/seed.py` imports it transactionally.
- `app/models.py` defines the catalogue, user, token, cart, cart line, confirmation and order tables. Alembic records schema history.
- `app/auth.py` authenticates opaque bearer tokens by SHA-256 digest and expiry. No user ID is supplied as authorization.
- `app/commerce_schemas.py` defines typed inputs and outputs. `app/commerce.py` centralizes business rules; `app/commerce_api.py` is the REST adapter.
- Search returns eligible dishes only and excludes untrusted descriptions. Cart writes validate canonical database data against the authenticated profile plus persisted requested constraints.
- A preview locks the user transaction, validates the cart, hashes the quote and profile, and stores a random token's digest. Placement checks ownership, expiry, one-use state, revision and fingerprint, then revalidates and creates an order atomically. Orders above ₹2,000 require two separate token uses; the agent must obtain human consent twice.
- The state simulator advances based on order creation time; tracking/list/cancel persist current status. Orders are isolated by owner.
- `app/mcp_server.py` exposes these exact shared services with official MCP SDK FastMCP, typed tool definitions, request-level bearer authentication, SDK host/origin validation and stateless Streamable HTTP. The SDK lifespan runs inside the FastAPI lifespan. Module 4 will orchestrate genuine LLM tool calls and keep user consent outside model control.

## Limitations
MCP is tested over local TCP HTTP, not publicly deployed. No LLM agent, UI, actual shipping/payment, full operational load testing or official evaluation yet. Local tests exercise SQLite; PostgreSQL DDL compilation is not live verification. See README and DECISIONS for explicit assumptions.

## Genie (Module 4)
```text
Authenticated UI / API client
      | POST /api/chat or /api/chat/stream
      v
  Chat API --------> user-scoped chat history + short-lived consent (DB)
      |
      v
  Bounded Genie orchestrator <--> Gemini native function calling
      |                              (never receives checkout capability)
      | official MCP ClientSession + Streamable HTTP via ASGI transport
      v
   /mcp -> auth -> shared commerce guardrails -> SQLite/PostgreSQL
      ^
      |
  Explicit human confirm handler (not the LLM) -> place_order
```
SSE emits real tool start/result plus final answer/metrics. Every chat turn acquires a short database lease, releases DB transactions before provider/tool requests and revokes previous pending consent. A successful verified preview stops the model loop and gives the UI a safe reference. The actual placement proof is only kept server-side for the next explicit confirmation. Commerce validates proof expiry, cart revision and fingerprint, and also enforces second confirmation for high value.

## Module 5 — same-origin web application
```text
React + Vite compiled UI (FastAPI GET /)
  ├── /api/auth/*      -> opaque account bearer
  ├── /api/profile     -> authenticated preferences
  ├── /api/restaurants -> official catalogue via commerce filters
  ├── /api/cart        -> shared transactional cart
  ├── /api/orders      -> server preview/explicit confirmation/tracking
  └── /api/chat/stream -> Genie backend -> MCP SDK client -> same commerce
```
FastAPI serves only the production index, fixed food hero asset and built /assets directory, before the existing root MCP transport mount. Development proxy avoids CORS changes. SSE is parsed via authenticated fetch rather than EventSource (which cannot set the existing bearer header). No provider SDK/key in the browser. Pending manual confirmation capability remains in React memory; Genie returns a safe public reference only. No automatic placement or mutation retry.
