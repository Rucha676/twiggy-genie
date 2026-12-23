# Module 1 verification

Executed in the ChatGPT Linux workspace (Python 3.12.16) with all versions in requirements.txt installed:

- `python -m pytest -q`: **37 passed, 4 warnings in 13.01s**.
- Includes the 10 original Module 0 tests and 27 added test cases.
- Fresh SQLite Alembic migration, official data seed (120, 3000, 3133), schema drift check, readiness, and exact evaluation-token contract verified in the migration integration test.
- PostgreSQL migration SQL compiled offline successfully. This does not establish successful operation against a real PostgreSQL server.
- Warnings: dependency API deprecations in AnyIO/Starlette and Alembic config path separator. No test failed.
- Local Windows/Python 3.13 verification, real PostgreSQL deployment, actual MCP client and LLM evaluations are still pending.

The original fixture checks passed. No original data files are included in this overlay ZIP; keep the existing data/official directory intact.
