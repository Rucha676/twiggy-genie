# Module 2 verification

ChatGPT workspace, Linux, Python 3.12.16, direct dependency versions from requirements.txt.

- Full suite: **66 passed, 2 warnings in 25.84s**.
- 37 prior Module 0/1 tests plus 29 new test cases covering commerce and upgrading an existing Module 1 database.
- Official fixtures checks passed; no fixture changes. Seeder returned (120, 3000, 3133).
- Verified SQLite migration from revision a63004dc6d19 to 1d51282c5e86 with existing catalogue/user/token retained and successful cart creation; schema drift check passed.
- Verified diet and allergy restrictions, cumulative budgets, persisted explicit constraints, closed restaurants, city isolation, ETA, search filters, cart edits, confirmation replay/expiry/staleness, large-order second confirmation, order access/cancellation, state transitions, and a two-thread duplicate placement check.
- Generated PostgreSQL DDL offline successfully. Actual live PostgreSQL behavior remains unverified.
- Two remaining warnings are third-party dependency deprecations. No failures.
- Pending on Rucha's laptop: rerun this full suite on Windows/Python 3.13 after migrating the actual existing database. These tests are not M6 official 40-intent LLM evaluations.
