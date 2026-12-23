"""Optional browser integration smoke (Playwright). Real API, DB and MCP; scripted LLM.
Run after npm run build. Does not need a Gemini key or make real purchases.
Install Playwright separately for this developer-only test:
    python -m pip install playwright
    python -m playwright install chromium
"""
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Thread
import time

import uvicorn
from playwright.sync_api import sync_playwright, expect
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import make_engine
from app.llm import ModelTurn
from app.main import create_app
from app.models import Base, Order
from app.seed import seed


class BrowserTestProvider:
    def __init__(self):
        self.steps = iter([
            {"name": "search_restaurants", "args": {"query": "Mysore Masala Dosa"}},
            {"name": "add_to_cart", "args": {"dish_id": "D0001", "quantity": 7}},
            {"name": "preview_order", "args": {}},
        ])

    async def generate(self, instruction, contents, tools):
        assert "place_order" not in {tool["name"] for tool in tools}
        return ModelTurn({"role": "model", "parts": [{"functionCall": next(self.steps)}]},
                         {"promptTokenCount": 60, "candidatesTokenCount": 15})


def run():
    assert Path("frontend/dist/index.html").exists(), "Build the frontend first"
    screenshots = os.getenv("FRONTEND_SCREENSHOTS")
    if screenshots:
        Path(screenshots).mkdir(parents=True, exist_ok=True)

    def capture(page, name):
        if screenshots:
            page.screenshot(path=str(Path(screenshots) / f"{name}.png"), full_page=True)

    with TemporaryDirectory() as td:
        engine = make_engine(f"sqlite:///{Path(td) / 'browser.db'}")
        Base.metadata.create_all(engine)
        seed(engine)
        app = create_app(Settings(), engine=engine)
        app.state.genie_provider = BrowserTestProvider()
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False, lifespan="on"))
        thread = Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
        thread.start()
        errors = []
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(.025)
            assert server.started
            with sync_playwright() as playwright:
                kwargs = {"headless": True}
                if os.getenv("CHROMIUM_PATH"):
                    kwargs["executable_path"] = os.environ["CHROMIUM_PATH"]
                    kwargs["args"] = ["--no-sandbox"]
                browser = playwright.chromium.launch(**kwargs)
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{port}/")
                expect(page.get_by_role("heading", name="What are you craving?")).to_be_visible()
                expect(page.locator(".auth-food img")).to_be_visible()
                capture(page, "01-auth")
                page.get_by_role("button", name="Create an account").click()
                page.get_by_label("Email address").fill("browser@example.test")
                page.get_by_label("Password").fill("test-password-123")
                page.get_by_role("button", name="Peanut", exact=True).click()
                page.get_by_label("Budget per order (optional)").fill("4000")
                page.get_by_role("button", name="Create account").click()
                expect(page.get_by_role("heading", name="What's on your mind?")).to_be_visible()
                capture(page, "02-genie")
                page.get_by_role("button", name="Explore", exact=True).click()
                expect(page.locator(".restaurant-card").first).to_be_visible(timeout=15000)
                page.get_by_label("Search food or restaurants").fill("Mysore Masala Dosa")
                page.get_by_role("button", name="Search", exact=True).click()
                expect(page.locator(".restaurant-card").filter(has_text="Chaat Hub 1").first).to_be_visible()
                capture(page, "03-explore")
                page.locator(".restaurant-card").filter(has_text="Chaat Hub 1").first.click()
                expect(page.locator(".dish-row").first).to_contain_text("Mysore Masala Dosa")
                page.locator(".dish-row").first.get_by_role("button", name="Add").click()
                expect(page.locator(".cart-info")).to_contain_text("Mysore Masala Dosa")
                page.get_by_role("button", name="Close menu", exact=True).click()
                page.get_by_role("button", name="Increase Mysore Masala Dosa").click()
                expect(page.locator(".qty span")).to_have_text("2")
                page.get_by_role("button", name="Decrease Mysore Masala Dosa").click()
                expect(page.locator(".qty span")).to_have_text("1")
                page.get_by_role("button", name="Review order", exact=True).click()
                expect(page.get_by_role("dialog", name="Review order")).to_be_visible()
                with Session(engine) as db:
                    assert db.scalar(select(func.count()).select_from(Order)) == 0
                page.get_by_role("button", name="Confirm order", exact=True).click()
                expect(page.get_by_role("heading", name="Your orders")).to_be_visible()
                expect(page.locator(".order-card")).to_have_count(1)
                print("PASS: signup, search, menu, quantity editing, real manual checkout")
                page.get_by_role("button", name="Genie", exact=True).click()
                page.get_by_label("Message Genie").fill("Order seven Mysore Masala Dosas.")
                page.get_by_role("button", name="Send message").click()
                expect(page.get_by_role("heading", name="Review your order")).to_be_visible(timeout=20000)
                expect(page.locator(".activity")).to_contain_text("3 calls")
                capture(page, "04-chat-review")
                page.get_by_role("button", name="Confirm order", exact=True).click()
                expect(page.get_by_role("heading", name="Confirm again")).to_be_visible(timeout=15000)
                with Session(engine) as db:
                    assert db.scalar(select(func.count()).select_from(Order)) == 1
                page.get_by_role("button", name="Confirm again", exact=True).click()
                expect(page.locator(".success-box")).to_contain_text("Simulated order placed")
                page.get_by_role("button", name="Orders", exact=True).click()
                expect(page.locator(".order-card")).to_have_count(2)
                capture(page, "05-orders")
                print("PASS: real SSE, actual MCP tool activity, order preview and two-stage high-value consent")
                page.set_viewport_size({"width": 390, "height": 844})
                page.get_by_role("button", name="Open menu").click()
                page.get_by_role("button", name="Genie", exact=True).click()
                expect(page.get_by_label("Message Genie")).to_be_visible()
                # Browser width is the assertion; no hidden horizontal overflow.
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                capture(page, "06-mobile")
                page.get_by_role("button", name="Cart 0").click()
                expect(page.get_by_role("heading", name="Your cart")).to_be_visible()
                page.get_by_role("button", name="Close cart", exact=True).last.click()
                page.get_by_role("button", name="Open menu").click()
                page.get_by_role("button", name="Sign out").click()
                expect(page.get_by_role("heading", name="What are you craving?")).to_be_visible()
                page.get_by_label("Email address").fill("browser@example.test")
                page.get_by_label("Password").fill("test-password-123")
                page.get_by_role("button", name="Sign in", exact=True).click()
                expect(page.get_by_label("Message Genie")).to_be_visible()
                expect(page.locator(".message.assistant").last).to_contain_text("Simulated order placed")
                browser.close()
                assert not errors, errors
                print("PASS: mobile layout, mobile cart drawer and sign out; no page errors")
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            sock.close()
            engine.dispose()


if __name__ == "__main__":
    run()
