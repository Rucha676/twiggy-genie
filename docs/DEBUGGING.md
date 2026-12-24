# Real debugging and verification log

## Cloud catalogue seeding (verified on hosted Neon)

**Symptom:** On Windows, `python -m app.seed` had no output for several minutes after a successful Alembic migration. Rucha interrupted it with Ctrl+C. The trace ended in psycopg cursor execution during ORM `Session.merge` of a dish; this confirmed DB inserts were in progress rather than a migration or credential failure.

**Diagnosis:** The original ORM merge approach performed many sequential database operations for 120 restaurants, 3,000 dishes and their allergens. Remote database round-trip latency made the method inefficient.

**Fix:** Replaced per-record ORM merges with bounded 80-row SQLite/PostgreSQL upserts, bulk synchronization scoped to official dish IDs, and one transaction. Added flushed progress messages. Repeated seeds preserve catalogue IDs, update changed fields and replace stale allergen associations without duplicating items. Existing cart/order rows are not deleted.

**Evidence:** A new regression verifies exact catalogue restoration and fewer than 150 SQL cursor executions for the fixture. Rucha reran the same command against Neon and observed `(120, 3000, 3133)`; Windows regression: 93 passed, 2 warnings. No before/after wall-clock benchmark was recorded, so no speedup multiplier is claimed. Commit 26777ab.

## Public deployment and MCP

**Risk found by independent Claude review:** SDK hosts initially allowed only loopback and frontend needed to be compiled; a public MCP request could return 421. Docker multi-stage build, Render Blueprint, exact public-host allowlist and deployment smoke were added by Claude. Rucha created a Neon Singapore project, migrated/seeded it from her laptop and deployed the GitHub repository on Render. Render showed Live at commit 26777ab; the full live smoke reported ALL CHECKS PASSED. The free service may sleep; deployment smoke is a point-in-time test, not an SLA.

## Provider and evaluation

Genie locally passed real Gemini smoke on Rucha's key, and live UI demonstrated a filtered simulated order, explicit confirmation and order tracking. Unit/provider mock tests cover state and error paths, not semantic accuracy.

The evaluation harness was implemented by ChatGPT independently from app logic. Full regression in the development workspace: 98 passed, 3 dependency warnings. Real live evaluation runs are separate. Initial three samples: 2 pass (including text-heuristic outcomes), 1 needs manual review; no observed fail in that partial run. No overall accuracy claim until the final report is available.

Further issues identified in review but not yet claimed fixed: provider quota/network failure handling, sticky cart constraints, ambiguous group-order budget semantics, recommendation text grounding, and a sample restaurant absent from the profile city. Do not widen safety filters just to improve a score.
