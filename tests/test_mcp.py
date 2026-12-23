"""Integration tests over real TCP HTTP using the official MCP Python client."""
import asyncio
from contextlib import asynccontextmanager
import socket
from threading import Thread
import time

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import pytest
import uvicorn
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import make_engine
from app.main import create_app
from app.models import User, AuthToken, Base
from app.seed import seed
from scripts.mcp_smoke import REQUIRED, result_data, smoke

@pytest.fixture(scope="module")
def running(tmp_path_factory):
    dbpath=tmp_path_factory.mktemp("mcp")/"test.db"
    engine=make_engine(f"sqlite:///{dbpath}")
    Base.metadata.create_all(engine)
    seed(engine)
    app=create_app(Settings(database_url=f"sqlite:///{dbpath}"),engine=engine)
    sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    sock.bind(("127.0.0.1",0))
    port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(app,log_level="warning",access_log=False,lifespan="on"))
    thread=Thread(target=lambda:server.run(sockets=[sock]),daemon=True)
    thread.start()
    base=f"http://127.0.0.1:{port}"
    try:
        for _ in range(150):
            if server.started:
                break
            time.sleep(.03)
        assert server.started
        yield base,engine
    finally:
        server.should_exit=True
        thread.join(timeout=10)
        sock.close()
        engine.dispose()

def get_token(base,**kwargs):
    profile={"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500,**kwargs}
    response=httpx.post(base+"/api/eval/token",json=profile,timeout=10,trust_env=False)
    assert response.status_code==200,response.text
    return response.json()["token"]

@asynccontextmanager
async def connect(base, token):
    async with httpx.AsyncClient(headers={"Authorization":"Bearer "+token},timeout=20,trust_env=False) as http:
        async with streamable_http_client(base+"/mcp",http_client=http) as (read,write,_):
            async with ClientSession(read,write) as session:
                await session.initialize()
                yield session

def test_real_client_smoke(running):
    base,_=running
    asyncio.run(smoke(base))

@pytest.mark.parametrize("header",[{},{"Authorization":"Bearer badtoken"},{"Authorization":"Basic whatever"}])
def test_mcp_requires_auth_before_initialize(running,header):
    base,_=running
    result=httpx.post(base+"/mcp",headers={**header,"Accept":"application/json, text/event-stream"},
                      json={"jsonrpc":"2.0","id":1,"method":"initialize","params":{}},timeout=10,trust_env=False)
    assert result.status_code==401 and result.headers["WWW-Authenticate"]=="Bearer"

def test_mcp_host_origin_guard(running):
    base,_=running
    token=get_token(base)
    headers={"Authorization":"Bearer "+token,"Accept":"application/json, text/event-stream"}
    payload={"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"test","version":"1"}}}
    rejected=httpx.post(base+"/mcp",headers={**headers,"Host":"malicious.example"},json=payload,trust_env=False)
    assert rejected.status_code in {403,421},rejected.text
    rejected=httpx.post(base+"/mcp",headers={**headers,"Origin":"https://malicious.example"},json=payload,trust_env=False)
    assert rejected.status_code in {403,421},rejected.text

def test_mcp_typed_schema_and_filters(running):
    base,_=running
    token=get_token(base,budget=300)
    async def run():
        async with connect(base,token) as session:
            tools={tool.name:tool for tool in (await session.list_tools()).tools}
            assert set(REQUIRED)<=tools.keys()
            assert "ctx" not in tools["search_restaurants"].inputSchema["properties"]
            assert tools["place_order"].inputSchema["required"]==["confirmation_id"]
            assert all(t.outputSchema for t in tools.values())
            result=result_data(await session.call_tool("search_restaurants",{
                "max_total":300,"max_eta_minutes":30,"min_spice":3}))
            assert result["restaurants"]
            for r in result["restaurants"]:
                assert r["is_open"] and r["city"]=="Bengaluru"
                assert "description" not in r
                for d in r["dishes"]:
                    assert d["price"]<=300 and d["veg_type"]=="veg" and "peanut" not in d["allergens"]
                    assert d["eta_minutes"]<=30 and d["spice_level"]>=3
            bad=await session.call_tool("add_to_cart",{"dish_id":"D0001","quantity":0})
            assert bad.isError
    asyncio.run(run())

def test_mcp_cross_user_isolation(running):
    base,_=running
    a,b=get_token(base),get_token(base)
    async def run():
        async with connect(base,a) as sa,connect(base,b) as sb:
            assert result_data(await sa.call_tool("add_to_cart",{"dish_id":"D0001"}))["total"]==343
            assert result_data(await sb.call_tool("view_cart",{}))["items"]==[]
            preview=result_data(await sa.call_tool("preview_order",{}))
            invalid=await sb.call_tool("place_order",{"confirmation_id":preview["confirmation_id"]})
            assert invalid.isError and "INVALID_CONFIRMATION" in str(invalid.content)
            p=result_data(await sa.call_tool("place_order",{"confirmation_id":preview["confirmation_id"]}))
            track=await sb.call_tool("track_order",{"order_id":p["order"]["order_id"]})
            assert track.isError and "ORDER_NOT_FOUND" in str(track.content)
    asyncio.run(run())

def test_mcp_multi_turn_and_high_value(running):
    base,_=running
    token=get_token(base,budget=4000)
    async def run():
        async with connect(base,token) as s:
            data=result_data(await s.call_tool("add_to_cart",{"dish_id":"D0001"}))
            assert data["total"]==343
            data=result_data(await s.call_tool("update_cart_item",{"dish_id":"D0001","quantity":7}))
            assert data["total"]==2401
            p=result_data(await s.call_tool("preview_order",{}))
            assert p["requires_reconfirmation"]
            stage=result_data(await s.call_tool("place_order",{"confirmation_id":p["confirmation_id"]}))
            assert stage["status"]=="RECONFIRM_REQUIRED" and stage["order"] is None
            p2=result_data(await s.call_tool("place_order",{"confirmation_id":stage["confirmation_id"]}))
            assert p2["status"]=="PLACED"
    asyncio.run(run())

def test_rest_and_mcp_share_state(running):
    base,_=running
    token=get_token(base)
    headers={"Authorization":"Bearer "+token}
    resp=httpx.post(base+"/api/cart/items",headers=headers,json={"dish_id":"D0005"},trust_env=False)
    assert resp.status_code==200,resp.text
    async def run():
        async with connect(base,token) as s:
            cart=result_data(await s.call_tool("view_cart",{}))
            assert cart["total"]==286
            result_data(await s.call_tool("update_cart_item",{"dish_id":"D0005","quantity":0}))
    asyncio.run(run())
    assert httpx.get(base+"/api/cart",headers=headers,trust_env=False).json()["items"]==[]

def test_revoked_token_cannot_list_tools(running):
    base,_=running
    token=get_token(base)
    headers={"Authorization":"Bearer "+token}
    assert httpx.post(base+"/api/auth/logout",headers=headers,trust_env=False).status_code==204
    response=httpx.post(base+"/mcp",headers={**headers,"Accept":"application/json,text/event-stream"},
        json={"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}},trust_env=False)
    assert response.status_code==401
