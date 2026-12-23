# Module 3 verification

ChatGPT Linux workspace, Python 3.12.16, official MCP Python SDK 1.29.0.

- Full regression suite: **76 passed, 3 warnings in 34.88s** (66 prior tests and 10 additional protocol cases).
- Real Uvicorn loopback TCP server with official Python MCP ClientSession over Streamable HTTP.
- Verified required 8 tools plus 5 supplementary tools are discovered with typed input/output schemas; exact /mcp path works.
- Verified 401 before initialization without/with invalid bearer token, revoked token cannot list tools, Host/Origin rejection, actual tool calls, dietary/allergen/budget filters, cart updates, simulated order, reconfirmation, replay rejection, per-user isolation, and REST/MCP shared state.
- Independent real **MCP Inspector CLI 2.20.0** (Node.js) connected to running server at http://127.0.0.1:8765/mcp using freshly generated test token. tools/list returned 13 tools. tools/call view_cart succeeded with total=0. No token saved in repository.
- Original fixtures and previous tests remain intact. No schema changes from Module 2.
- Initial smoke run failed because HTTPX picked up the workspace SOCKS proxy without socksio; using direct loopback transport (trust_env=False) solved it. A cleanup typo in a thread join was fixed before full suite run.
- Remaining warnings: third-party AnyIO/Starlette/Pydantic-settings deprecations or incomplete forward reference warning; no failing tests.
- Windows/Python 3.13 verification, live PostgreSQL, public remote deployment, Genie agent, UI, and official LLM evaluations remain pending.
