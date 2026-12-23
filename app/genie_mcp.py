"""Genie uses the real MCP Streamable HTTP protocol over an in-process ASGI transport."""
from contextlib import asynccontextmanager
import json
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

# Explicit allowlist. Checkout is deliberately NOT a model-callable tool.
MODEL_TOOLS = frozenset({
    "search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order",
    "track_order", "cancel_order", "update_cart_item", "replace_cart_item",
    "set_cart_constraints", "clear_cart", "list_orders",
})


@asynccontextmanager
async def connect(app, token):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, headers={"Authorization": "Bearer " + token},
                                timeout=20, trust_env=False) as client:
        async with streamable_http_client("http://localhost/mcp", http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


async def declarations(session):
    return [{"name": tool.name, "description": tool.description or "",
             "parametersJsonSchema": tool.inputSchema}
            for tool in (await session.list_tools()).tools if tool.name in MODEL_TOOLS]


def redact(value):
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items() if k.casefold() not in {
            "confirmation_id", "token", "authorization", "api_key", "password", "address",
            "thoughtsignature", "thought_signature"}}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


async def invoke(session, name, args):
    result = await session.call_tool(name, args)
    if not result.isError:
        return True, result.structuredContent or {}
    # MCP's server supplies errors as JSON inside a text block. Never forward
    # unexpected error messages (which could contain raw arguments or secrets).
    for item in result.content:
        raw = getattr(item, "text", "")
        start = raw.find("{")
        if start >= 0:
            try:
                data = json.loads(raw[start:])
                if isinstance(data, dict) and isinstance(data.get("code"), str):
                    return False, redact(data)
            except ValueError:
                pass
    return False, {"code": "TOOL_REJECTED", "message": "Tool could not complete the request."}
