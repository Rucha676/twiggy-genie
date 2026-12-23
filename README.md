# Twiggy Genie

India AI Open 2026 — AI Engineer (Build). Fictional food-ordering service.

**Current milestone:** Module 1, catalogue and authentication. Commerce, MCP transport, Genie agent, frontend, official LLM evaluation and public deployment are not implemented yet.

## Local setup (Windows PowerShell)

Prerequisites: Python 3.13 (user's local environment), Git; approved competition dataset supplied by the organizer. Place all six original files under `data/official/`; this directory is ignored by Git. Keep their original IDs and contents. Files are not included in the Module 1 update.

From the existing repository root:

```powershell
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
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
- Authentication alone does not prove ordering consent. Future commerce/MCP modules must enforce all order authorization, deterministic allergy/diet/budget/ETA checks and confirmation state.
- Local HTTP is for development only. Use HTTPS in deployment.
- Tests in this milestone are foundation, authentication and migration tests, not the official 40 LLM evaluations.

## AI assistance

The initial catalogue module was developed with Claude and locally verified by Rucha. Module 1 was generated with ChatGPT and tested separately in its workspace; Rucha must rerun and inspect it locally before committing. This record describes actual assistance, not claimed student-authored code.
