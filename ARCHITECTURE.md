# Twiggy Genie — architecture

## Deployed system

```mermaid
flowchart TD
    UI[React/Vite browser] -->|HTTPS REST and SSE| API[FastAPI on Render]
    EXT[External MCP client] -->|HTTPS Streamable HTTP bearer| MCP[MCP adapter]
    API --> AUTH[Bearer authentication]
    API --> CHAT[Genie orchestrator]
    CHAT <-->|Native function calling| LLM[Gemini API]
    CHAT -->|Official MCP client over ASGI| MCP
    MCP --> AUTH
    AUTH --> CORE[Shared commerce service]
    CORE --> GUARD[Deterministic constraints and transactional confirmation]
    CORE --> DB[(Neon PostgreSQL)]
    GUARD --> DB
    CHAT --> DB
    HUMAN[Explicit human approval] --> CHAT
    CHAT -->|Server-only place_order after consent| MCP
```

Render builds the React/Vite frontend in a Docker multi-stage build, then serves its static assets and REST/SSE/MCP from a non-root Python FastAPI process. Alembic upgrades schema on startup; the laptop seeds Neon once using official JSON. The dataset never needs to enter the public repository or image. SQLite is the local development/test option.

## Request and action flow

1. A normal signup/login returns a random expiring opaque bearer; only the SHA-256 digest is stored. Argon2id hashes passwords. The evaluator endpoint creates an independent immutable test profile. No caller-supplied user ID is used as authority.
2. Authenticated chat records bounded history and acquires a short database lease, without keeping a transaction open during LLM requests.
3. Gemini receives bounded history/profile fields, discovered typed MCP function declarations and redacted real tool outputs. It plans actions; the official MCP SDK client executes the same tools exposed to an external client. Raw restaurant descriptions are excluded. The provider key, token and checkout proof never enter the model prompt.
4. Shared commerce resolves canonical dish IDs and validates diet, allergens, price, ETA, delivery city and open flag on each mutation. Constraints combine the profile and stricter current-order rules. Database transaction locking serializes changes for one user.
5. Preview verifies the current cart, creates a short-lived random proof bound to the quote, revision and profile fingerprint. The internal chat agent returns only a public confirmation reference; the actual capability stays server-side. Subsequent messages consume/revoke existing consent. The LLM lacks a placement function.
6. Explicit user approval of the current reference triggers server-side placement. A second approval is required for totals above ₹2,000; stale/consumed/expired proofs fail. A unique confirmation digest protects against duplicate creation in addition to locking.
7. SSE emits real tool start/result events plus final response, not per-token Gemini output. Authenticated REST provides cart, order state and profile. Accelerated order lifecycle simulates fulfillment and permits cancellation only before dispatch.

## Engineering and trust boundaries

- PostgreSQL transactions, row-level user isolation, hashed bearer and confirmation tokens, bounded request/tool loops. MCP protects initialize/list/call with bearer and restricts DNS-rebinding host/origin; Render's public hostname is auto-allowed.
- One restaurant per cart, INR integer prices, no invented charges. ETA uses max dish prep + travel time at an assumed 30 km/h, abbreviated location via city-average coordinates when profile has no address coordinates.
- An external MCP client's valid preview proof cannot independently establish that the client's human approved. Its instructions require explicit human approval; Genie separately enforces it through server-side chat state.
- Evaluation harness outside the application mints independent profiles, calls real SSE, and compares state against raw official catalogue. It produces measured outcome/guardrail/cost/latency reports with explicit manual-review cases; expectations are never fed to the agent.
- Live deployment verified by Rucha's successful full smoke. Local PostgreSQL concurrency was also independently checked by Claude on pre-deployment code. No distributed load testing or uptime guarantee; free-tier cold starts, provider limits, per-instance rate limiter and sticky order constraints are known limitations.
