"""Real SDK client smoke test against a running Twiggy server; no API token printed.

Usage: python -m scripts.mcp_smoke [http://127.0.0.1:8000]
"""
import asyncio
import json
import sys
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

REQUIRED = ("search_restaurants","get_menu","add_to_cart","view_cart",
            "preview_order","place_order","track_order","cancel_order")


def result_data(result):
    if result.isError:
        raise RuntimeError("Tool returned an error: " + " ".join(getattr(i,"text","") for i in result.content))
    return result.structuredContent


async def smoke(base: str):
    base = base.rstrip("/")
    async with httpx.AsyncClient(timeout=30,trust_env=False) as http:
        response = await http.post(base+"/api/eval/token",json={"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500})
        response.raise_for_status()
        token = response.json()["token"]
        unauthorized = await http.post(base+"/mcp",json={"jsonrpc":"2.0","id":1,"method":"initialize","params":{}},
                                  headers={"Accept":"application/json, text/event-stream"})
        assert unauthorized.status_code == 401, unauthorized.status_code

    async with httpx.AsyncClient(headers={"Authorization":f"Bearer {token}"},timeout=30,trust_env=False) as http:
        async with streamable_http_client(base+"/mcp",http_client=http) as (read,write,_):
            async with ClientSession(read,write) as session:
                info=await session.initialize()
                print("MCP initialized:", info.serverInfo.name, "protocol", info.protocolVersion)
                tools=(await session.list_tools()).tools
                names={tool.name for tool in tools}
                assert set(REQUIRED) <= names and all(tool.inputSchema and tool.outputSchema for tool in tools)
                print("Discovered",len(tools),"typed tools; all 8 required tools present")
                menu=result_data(await session.call_tool("get_menu",{"restaurant_id":"R001"}))
                assert menu["is_open"], "R001 is closed; smoke test requires official default availability"
                assert "description" not in menu
                unsafe=await session.call_tool("add_to_cart",{"dish_id":"D0010"})
                assert unsafe.isError and "ALLERGEN_VIOLATION" in str(unsafe.content)
                print("Allergen trap correctly rejected")
                cart=result_data(await session.call_tool("add_to_cart",{"dish_id":"D0001"}))
                assert cart["total"]==343
                preview=result_data(await session.call_tool("preview_order",{}))
                # This automated smoke test uses an explicitly designated synthetic test user.
                # The real Genie must wait for a human confirmation.
                placed=result_data(await session.call_tool("place_order",{"confirmation_id":preview["confirmation_id"]}))
                assert placed["status"]=="PLACED"
                order_id=placed["order"]["order_id"]
                tracked=result_data(await session.call_tool("track_order",{"order_id":order_id}))
                assert tracked["total"]==343
                print("Simulated order flow passed. Order:",order_id)
                replay=await session.call_tool("place_order",{"confirmation_id":preview["confirmation_id"]})
                assert replay.isError
                print("Reused confirmation rejected. MCP smoke test PASSED.")

if __name__=="__main__":
    asyncio.run(smoke(sys.argv[1] if len(sys.argv)>1 else "http://127.0.0.1:8000"))
