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
