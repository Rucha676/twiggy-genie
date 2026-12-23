# Module 4 verification (workspace)

Date: 2026-12-24 IST. Linux / Python 3.12.16.

Command: `python -m pytest -q`

Observed: **86 passed, 3 warnings in 47.46s.**

Includes all 76 previous tests and 10 new Genie tests. These cover:
- Actual authenticated MCP Streamable HTTP via official SDK client and ASGI transport.
- Verified preview and deterministic human-only checkout, cross-user session isolation, secret redaction, replay rejection.
- Two separate confirmations for >₹2,000, stale public reference rejection, and stale cart rejection after external REST edit.
- Unknown/forbidden model tool call blocked; profile allergy enforcement; bounded persisted conversational history.
- Actual SSE tool events, explicit budget constraints and commerce rejection, ambiguous "yes but change" not treated as consent.
- Native Gemini REST payload/response round trip using httpx.MockTransport, including original thoughtSignature, function ID and usage; sanitized quota errors and provider errors.
- Existing migration regression and real external TCP MCP tests still pass.

Warnings: existing Starlette/httpx TestClient deprecation, Pydantic settings incomplete lifespan annotation, and environment pytest/AnyIO deprecation. No failing tests. An initial test expected an incorrect REST route/status and was corrected. A provider error was wrapped in an AnyIO exception group; handling inside the MCP context preserved the sanitized error. These were real testing findings.

Not verified here: a real Gemini API call (no personal API key used); free-tier project eligibility; live deployed PostgreSQL concurrency and public internet; official 40-intent LLM evaluation; browser UI. No claimed official pass rate. Run the provided live Genie smoke test locally after configuring the key, then record the real result.
