"""FastAPI app: chat endpoint, mock marketplace REST API, and the web UI."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .agent import SessionStore, make_agent
from .store import Forbidden, NotFound, Store
from .tools import TOOLS

STATIC = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="Mochi Market Support Bot")
store = Store()
sessions = SessionStore()
agent = make_agent(store)


class ChatIn(BaseModel):
    message: str
    session_id: str | None = None


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.post("/api/chat")
def chat(body: ChatIn) -> dict:
    if not body.message.strip():
        raise HTTPException(400, "Empty message")
    session = sessions.get(body.session_id)
    reply = agent.respond(session, body.message.strip())
    return {"session_id": session.id, "reply": reply.text, "trace": reply.trace,
            "escalated_ticket": reply.escalated_ticket, "mode": reply.mode}


@app.post("/api/reset/{session_id}")
def reset(session_id: str) -> dict:
    sessions.reset(session_id)
    return {"ok": True}


@app.get("/api/info")
def info() -> dict:
    return {"mode": agent.mode, "tools": [t["name"] for t in TOOLS]}


# ---- Mock backend REST API (what the tools would call in a real deployment) ----
def _guard(fn, *args):
    try:
        return fn(*args)
    except NotFound as e:
        raise HTTPException(404, str(e))
    except Forbidden as e:
        raise HTTPException(403, str(e))


@app.get("/api/orders/{order_id}")
def get_order(order_id: str, email: str) -> dict:
    return _guard(store.get_order, order_id, email)


@app.get("/api/orders/{order_id}/shipment")
def get_shipment(order_id: str, email: str) -> dict:
    return _guard(store.get_shipment, order_id, email)


@app.get("/api/policy/returns")
def policy(category: str | None = None) -> dict:
    return _guard(store.return_policy, category)


@app.get("/api/admin/tickets")
def tickets() -> list[dict]:
    return store.tickets()


@app.get("/api/admin/returns")
def returns() -> list[dict]:
    return store.returns()
