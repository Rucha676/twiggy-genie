"""FastAPI application factory. Migrate and seed before serving."""
from collections import OrderedDict
from contextlib import asynccontextmanager
import logging
from threading import Lock
import time
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api import router
from app.commerce_api import router as commerce_router
from app.commerce import CommerceError
from app.mcp_server import create_mcp
from app.config import Settings
from app.chat_api import router as chat_router
from app.llm import GeminiProvider
from app.frontend import mount_frontend
from app.db import make_engine, make_session_factory
from app.models import Dish, Restaurant, User, Cart, CartItem, Confirmation, Order, ChatSession

log = logging.getLogger("twiggy")


class LocalRateLimiter:
    """Bounded, per-process fixed-minute limiter. Distributed limiters are a deployment follow-up."""
    def __init__(self):
        self.buckets = OrderedDict()
        self.lock = Lock()

    def allowed(self, client: str, route: str, limit: int) -> bool:
        window = int(time.monotonic() // 60)
        key = (client, route)
        with self.lock:
            previous_window, count = self.buckets.get(key, (window, 0))
            count = count if previous_window == window else 0
            if count >= limit:
                return False
            self.buckets[key] = (window, count + 1)
            self.buckets.move_to_end(key)
            if len(self.buckets) > 10000:
                self.buckets.popitem(last=False)
            return True


def create_app(settings: Settings | None = None, *, engine=None) -> FastAPI:
    settings = settings or Settings.from_env()
    owned = engine is None
    engine = engine if engine is not None else make_engine(settings.database_url)

    mcp, mcp_transport = create_mcp(engine)

    @asynccontextmanager
    async def lifespan(app):
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            if owned:
                engine.dispose()

    app = FastAPI(title="Twiggy Genie API", version="0.5.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.genie_provider = GeminiProvider(settings.gemini_api_key, settings.gemini_model)
    limiter = LocalRateLimiter()

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Do not echo raw request values (passwords, addresses, etc.).
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]})

    @app.exception_handler(CommerceError)
    async def commerce_error(request, exc):
        return JSONResponse(status_code=exc.status, content={"detail": {"code": exc.code,
            "message": exc.message, **exc.context}})

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, exc):
        # Avoid logging query parameters or connection credentials.
        log.error("database_operation_failed type=%s", type(exc).__name__)
        return JSONResponse(status_code=503, content={"detail": "Database unavailable"})

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        started = time.perf_counter()
        request_id = uuid4().hex
        path = request.url.path
        limit = {"/api/auth/signup": 20, "/api/auth/login": 20, "/api/eval/token": 120, "/api/chat": 20, "/api/chat/stream": 20}.get(path)
        if request.method == "POST" and limit and not limiter.allowed(
            request.client.host if request.client else "unknown", path, limit
        ):
            response = JSONResponse(status_code=429, content={"detail": "Too many requests"},
                                    headers={"Retry-After": "60"})
        else:
            response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        # No query strings, bodies, token values or passwords in application logs.
        route = request.scope.get("route")
        log.info("request_id=%s method=%s route=%s status=%s duration_ms=%.1f",
                 request_id, request.method, getattr(route, "path", "unmatched"),
                 response.status_code, (time.perf_counter() - started) * 1000)
        return response

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        try:
            with Session(engine) as db:
                db.execute(text("SELECT 1"))
                db.execute(select(User.id).limit(1))
                for model in (Cart, CartItem, Confirmation, Order, ChatSession):
                    db.execute(select(model).limit(1))
                counts = (db.scalar(select(func.count()).select_from(Restaurant)),
                          db.scalar(select(func.count()).select_from(Dish)))
                if counts != (120, 3000):
                    return JSONResponse(status_code=503, content={"status": "catalogue_not_seeded"})
        except SQLAlchemyError:
            return JSONResponse(status_code=503, content={"status": "database_not_ready"})
        return {"status": "ready"}

    app.include_router(router)
    app.include_router(commerce_router)
    app.include_router(chat_router)
    mount_frontend(app)
    # Root mount must be last: SDK defines exact /mcp route (no redirect).
    app.mount("/", mcp_transport)
    app.state.mcp = mcp
    return app


app = create_app()
