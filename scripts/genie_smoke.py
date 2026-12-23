"""Live Gemini + MCP browsing smoke test; no order placement or real purchases.

Start uvicorn with GEMINI_API_KEY configured, then:
    python -m scripts.genie_smoke
"""
import sys
import httpx


def smoke(base):
    with httpx.Client(base_url=base, timeout=130, trust_env=False) as client:
        profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}
        response = client.post("/api/eval/token", json=profile)
        response.raise_for_status()
        headers = {"Authorization": "Bearer " + response.json()["token"]}
        response = client.post("/api/chat", headers=headers, json={
            "message": "Please recommend one spicy vegetarian meal under 300 rupees delivered within 30 minutes, no peanuts. Recommendations only, do not add to cart or order."})
        response.raise_for_status()
        result = response.json()
        print("Genie:", result["reply"])
        print("Tool calls:", [(t["name"], t["ok"]) for t in result["tool_calls"]])
        print("Usage:", result["usage"])
        print("Elapsed ms:", result["elapsed_ms"])
        if result["error"]:
            raise SystemExit("Live Genie smoke failed: " + result["error"])
        assert result["usage"]["llm_calls"] > 0, "No provider call"
        assert any(t["name"] == "search_restaurants" and t["ok"] for t in result["tool_calls"]), "No successful MCP search"
        assert result["order"] is None and result["pending_confirmation"] is None, "Browsing must not place an order"
        cart = client.get("/api/cart", headers=headers)
        cart.raise_for_status()
        assert not cart.json()["items"], "Browsing must not modify cart items"
        print("LIVE GENIE SMOKE PASSED")


if __name__ == "__main__":
    smoke(sys.argv[1] if len(sys.argv)>1 else "http://127.0.0.1:8000")
