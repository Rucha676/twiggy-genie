"""Authenticated chat, durable bounded history, and SSE tool events."""
import asyncio
import json
import time
from typing import Literal
from uuid import uuid4

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import Field, model_validator
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.agent import MAX_HISTORY, TURN_TIMEOUT_SECONDS, consent_view, run_turn
from app.auth import authenticate_token, require_token
from app.commerce import lock_user
from app.models import ChatSession
from app.schemas import Input

router = APIRouter(prefix="/api/chat", tags=["Genie"])


class ChatInput(Input):
    session_id: str | None = Field(default=None, max_length=36)
    message: str = Field(default="", max_length=2000)
    action: Literal["confirm", "decline"] | None = None
    confirmation_ref: str | None = Field(default=None, max_length=36)

    @model_validator(mode="after")
    def validate_input(self):
        self.message = self.message.strip()
        if self.action:
            if not self.session_id or not self.confirmation_ref or self.message:
                raise ValueError("Confirmation action requires session_id and confirmation_ref, without a message")
        elif not self.message:
            raise ValueError("Please enter a message")
        return self


def begin(engine, raw, requested_id, confirmation_ref):
    """Serialize all chat turns for a user without holding DB locks over network calls."""
    with Session(engine, expire_on_commit=False) as db:
        user = authenticate_token(db, raw)
        lock_user(db, user)
        row = db.get(ChatSession, user.id)
        if requested_id and (row is None or row.id != requested_id):
            raise HTTPException(404, "Conversation not found")
        now = int(time.time())
        if row is None:
            row = ChatSession(user_id=user.id, id=str(uuid4()), messages=[], pending=None,
                              lease=None, lease_until=0, updated_at=now)
            db.add(row)
        if row.lease and row.lease_until > now:
            raise HTTPException(409, "A Genie turn is already running")
        if confirmation_ref and (row.pending is None or row.pending["id"] != confirmation_ref):
            raise HTTPException(409, "This confirmation is no longer current")
        pending = row.pending if requested_id else None
        # Invalidate the stored capability before executing any new chat turn,
        # including on a crash or client disconnect. The lease prevents reuse.
        row.pending = None
        lease = str(uuid4())
        row.lease, row.lease_until = lease, now + TURN_TIMEOUT_SECONDS + 40
        db.commit()
        return {"user_id": user.id, "session_id": row.id, "lease": lease,
                "history": row.messages, "pending": pending,
                "profile": {"diet": user.diet, "allergens": user.allergens,
                            "city": user.city, "budget": user.budget}}


def finish(engine, state, message, response, pending):
    with Session(engine) as db:
        row = db.get(ChatSession, state["user_id"])
        if row is None or row.lease != state["lease"]:
            return
        if response is not None:
            row.messages = (row.messages + [{"role": "user", "text": message},
                            {"role": "assistant", "text": response["reply"][:12000]}])[-MAX_HISTORY:]
            row.pending = pending
        row.lease = None
        row.lease_until = 0
        row.updated_at = int(time.time())
        db.commit()


def read_history(engine, raw):
    with Session(engine) as db:
        user = authenticate_token(db, raw)
        row = db.get(ChatSession, user.id)
        if row is None:
            return {"session_id": None, "messages": [], "pending_confirmation": None}
        pending = row.pending
        if pending and pending["expires_at"] <= int(time.time()):
            pending = None
        return {"session_id": row.id, "messages": row.messages, "pending_confirmation": consent_view(pending)}


async def execute(request, body, raw, state, emit):
    response, pending = None, None
    message = body.message or ("Confirm order" if body.action == "confirm" else "Decline confirmation")
    try:
        response, pending = await run_turn(request.app, raw, state["profile"], state["history"],
            message, state["pending"], body.action, body.confirmation_ref, emit)
        response["session_id"] = state["session_id"]
        return response
    finally:
        # On disconnect, don't leave a live reusable confirmation capability.
        with anyio.CancelScope(shield=True):
            await run_in_threadpool(finish, request.app.state.engine, state, message, response, pending)


@router.get("")
async def history(request: Request, raw: str = Depends(require_token)):
    return await run_in_threadpool(read_history, request.app.state.engine, raw)


@router.post("")
async def chat(body: ChatInput, request: Request, raw: str = Depends(require_token)):
    state = await run_in_threadpool(begin, request.app.state.engine, raw, body.session_id, body.confirmation_ref)
    async def ignore(event, payload):
        pass
    return await execute(request, body, raw, state, ignore)


@router.post("/stream")
async def stream(body: ChatInput, request: Request, raw: str = Depends(require_token)):
    state = await run_in_threadpool(begin, request.app.state.engine, raw, body.session_id, body.confirmation_ref)
    queue = asyncio.Queue()

    async def emit(event, payload):
        await queue.put((event, payload))

    async def worker():
        try:
            response = await execute(request, body, raw, state, emit)
            await emit("final", response)
        except Exception:
            await emit("error", {"message": "Genie could not save or finish the turn. Check your cart and recent orders."})

    def sse(event, payload):
        return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

    async def events():
        task = asyncio.create_task(worker())
        try:
            yield sse("session", {"session_id": state["session_id"]})
            while True:
                try:
                    event, payload = await asyncio.wait_for(queue.get(), timeout=10)
                except TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                yield sse(event, payload)
                if event in {"final", "error"}:
                    break
        finally:
            if not task.done():
                task.cancel()
            with anyio.CancelScope(shield=True):
                await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
