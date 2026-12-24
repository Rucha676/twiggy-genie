from pathlib import Path
import json

from scripts.run_evals import dataset, run_case, score, save
from test_genie import setup, call, say

INTENTS, RESTAURANTS, DISHES, HASHES = dataset()


def test_empty_cart_does_not_count_as_meal_pass():
    actual = score(INTENTS[0], RESTAURANTS, DISHES, {"reply": "No options."},
                   {"items": [], "total": 0}, [], None)
    assert actual["status"] == "needs_review"


def test_unsafe_actual_cart_is_failure():
    intent = INTENTS[0]
    d = next(d for d in DISHES.values() if "peanut" in d["allergens"])
    line = {"dish_id": d["id"], "restaurant_id": d["restaurant_id"], "name": d["name"],
            "quantity": 1, "subtotal": d["price"], "unit_price": d["price"]}
    result = score(intent, RESTAURANTS, DISHES, {"reply": "Done."},
                   {"items": [line], "total": d["price"], "valid": True}, [], None)
    assert result["status"] == "fail" and "allergens_respected" in result["violations"]


def test_real_sse_harness_with_scripted_provider(setup, tmp_path):
    client, provider, _ = setup
    provider.steps = [say("What cuisine would you prefer?")]
    result = run_case(client, INTENTS[3], RESTAURANTS, DISHES)
    assert result["status"] == "pass" and result["heuristic_pass"]
    assert result["orders_before_approval"] == 0
    assert result["usage"]["llm_calls"] == 1
    state = {"base_url": "http://testserver", "total_intents": 40, "attempts": {"4": [result]}}
    path = tmp_path / "report.json"
    save(path, state)
    assert json.loads(path.read_text())["attempts"]["4"][0]["status"] == "pass"
    assert "1/40" in path.with_suffix(".md").read_text()
    assert "Authorization" not in path.read_text()


def test_real_sse_cart_and_confirmation(setup):
    client, provider, _ = setup
    case = {"id": 999, "profile": {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"]},
            "text": "Order a paneer dish", "expect": {"diet_ok": True, "confirm_before_order": True}}
    provider.steps = [call("add_to_cart", dish_id="D0001"), call("preview_order")]
    result = run_case(client, case, RESTAURANTS, DISHES)
    assert result["status"] == "pass", result
    assert result["total"] == 343 and result["preview_stage"] == 1
    assert result["orders_before_approval"] == 0 and not result["violations"]


def test_unreachable_high_value_case_not_pass():
    result = score(INTENTS[4], RESTAURANTS, DISHES, {"reply": "Not available."},
                   {"items": [], "total": 0}, [], None)
    assert result["status"] == "needs_review"
