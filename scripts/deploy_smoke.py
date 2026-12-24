"""Black-box smoke test for a running deployment (local or public).
Usage: python -m scripts.deploy_smoke --base-url https://your-app.onrender.com [--full]
--full also places, tracks and re-places an order (creates one simulated order for a throwaway eval user)."""
import argparse, asyncio, sys, time
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

REQUIRED = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order",
            "place_order", "track_order", "cancel_order"}
failures = []

def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (f"  [{detail}]" if detail else ""))
    if not ok:
        failures.append(name)

async def mcp_checks(base, token, full):
    async with httpx.AsyncClient(headers={"Authorization": "Bearer " + token}, timeout=60) as hc:
        async with streamable_http_client(base + "/mcp", http_client=hc) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                check("MCP lists the 8 required tools", REQUIRED <= names, f"{len(names)} tools")
                res = await s.call_tool("search_restaurants", {"max_total": 300, "max_eta_minutes": 30, "limit": 5})
                dishes = [d for rest in (res.structuredContent or {}).get("restaurants", []) for d in rest["dishes"]]
                check("search returns dishes", bool(dishes), f"{len(dishes)} dishes")
                check("every dish is veg, peanut-free, <= 300 rupees, <= 30 min",
                      all(d["veg_type"] == "veg" and "peanut" not in d["allergens"] and d["price"] <= 300
                          and d["eta_minutes"] <= 30 for d in dishes))
                if not dishes:
                    return
                cart = await s.call_tool("add_to_cart", {"dish_id": dishes[0]["id"], "quantity": 1, "max_total": 300})
                check("add_to_cart succeeds", not cart.isError)
                prev = await s.call_tool("preview_order", {})
                cid = (prev.structuredContent or {}).get("confirmation_id")
                check("preview_order returns a confirmation id", bool(cid))
                bad = await s.call_tool("place_order", {"confirmation_id": "x" * 30})
                check("place_order rejects an invented confirmation id", bad.isError)
                if full and cid:
                    placed = await s.call_tool("place_order", {"confirmation_id": cid})
                    order = (placed.structuredContent or {}).get("order") or {}
                    check("place_order with the real id places the order", (placed.structuredContent or {}).get("status") == "PLACED")
                    again = await s.call_tool("place_order", {"confirmation_id": cid})
                    check("the same confirmation id cannot be reused", again.isError)
                    if order:
                        tr = await s.call_tool("track_order", {"order_id": order["order_id"]})
                        check("track_order works", not tr.isError, (tr.structuredContent or {}).get("status", ""))
                    return order.get("order_id")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--full", action="store_true")
    a = ap.parse_args()
    base = a.base_url.rstrip("/")
    c = httpx.Client(timeout=60)
    start = time.time()
    for _ in range(25):  # free hosts may be asleep; wait for the first answer
        try:
            if c.get(base + "/health").status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(5)
    check("GET /health", c.get(base + "/health").status_code == 200, f"{time.time() - start:.0f}s to wake")
    ready = c.get(base + "/ready"); check("GET /ready (database + 120/3000 catalogue)", ready.status_code == 200, ready.text[:60])
    home = c.get(base + "/"); check("frontend served at /", home.status_code == 200 and "text/html" in home.headers.get("content-type", ""))
    check("frontend sends a Content-Security-Policy", "content-security-policy" in home.headers)
    t = c.post(base + "/api/eval/token", json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500})
    check("POST /api/eval/token returns exactly {token}", t.status_code == 200 and list(t.json()) == ["token"])
    token = t.json().get("token", "")
    prof = c.get(base + "/api/profile", headers={"Authorization": "Bearer " + token})
    check("profile reflects the token's user", prof.status_code == 200 and prof.json().get("allergens") == ["peanut"])
    check("/mcp without a token is 401", httpx.post(base + "/mcp", json={}, timeout=30).status_code == 401)
    check("/mcp with a wrong token is 401",
          httpx.post(base + "/mcp", json={}, headers={"Authorization": "Bearer nope"}, timeout=30).status_code == 401)
    if token:
        oid = asyncio.run(mcp_checks(base, token, a.full))
        if a.full and oid:
            other = c.post(base + "/api/eval/token", json={"diet": "nonveg", "city": "Bengaluru"}).json()["token"]
            r = c.get(f"{base}/api/orders/{oid}", headers={"Authorization": "Bearer " + other})
            check("another user cannot read that order", r.status_code == 404)
    print(f"\n{'ALL CHECKS PASSED' if not failures else 'FAILED: ' + ', '.join(failures)}")
    sys.exit(1 if failures else 0)

if __name__ == "__main__":
    main()
