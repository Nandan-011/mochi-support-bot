"""The support agent: a hand-written Claude tool-use loop with per-session memory.

Flow for one customer message:
  1. Append the message to the session's history.
  2. Call Claude with the history and the tool schemas.
  3. If Claude asks for tools, run every requested tool against the backend,
     send all results back in one user turn, and call Claude again.
  4. Stop when Claude answers in plain text (or after MAX_STEPS).
Every tool call is recorded in a trace that the UI shows next to the chat.

Guardrail: if tools fail REPEATED_FAILURE_LIMIT times in a row, the code itself
opens a ticket, so a confused model cannot loop forever on bad lookups.
"""
from __future__ import annotations

import os
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from .store import Store
from .tools import TOOLS, run_tool, to_text

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("CLAUDE_EFFORT", "low")  # chat is a low-effort route; raise it if quality needs it
MAX_STEPS = 8
REPEATED_FAILURE_LIMIT = 3
MAX_HISTORY_MESSAGES = 60

SYSTEM_PROMPT = """You are Mochi, the customer support assistant for Mochi Market, an online marketplace in Japan.

How you work:
- Use the tools for every fact about orders, shipping, returns and policy. Never invent order details, dates, prices or tracking numbers.
- Before reading or changing an order, you need the order number and the email on the account. Ask for whichever is missing. Remember them for the rest of the conversation.
- For a return: check eligibility first, tell the customer the result and refund amount, and only create the return after they clearly say yes.
- Escalate to a human with escalate_to_human when the customer asks for a person, is upset, needs an exception to policy, has a payment or account problem, or when you are not confident. After escalating, give the ticket number and expected response time.
- Reply in the customer's language (Japanese or English). Keep replies short and friendly: 1-4 sentences, prices in yen like ¥12,800.
"""


@dataclass
class Session:
    id: str
    messages: list[Any] = field(default_factory=list)  # Claude message history (the memory)
    escalated_ticket: str | None = None
    updated: float = field(default_factory=time.time)


@dataclass
class Reply:
    text: str
    trace: list[dict]
    escalated_ticket: str | None
    mode: str


class SessionStore:
    """In-process conversation memory. Swap for Redis/Postgres in production."""

    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}

    def get(self, session_id: str | None) -> Session:
        if session_id and session_id in self._sessions:
            return self._sessions[session_id]
        s = Session(id=session_id or uuid.uuid4().hex[:12])
        self._sessions[s.id] = s
        return s

    def reset(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)


def _trim(messages: list) -> list:
    """Keep history bounded without splitting a tool_use from its tool_result."""
    if len(messages) <= MAX_HISTORY_MESSAGES:
        return messages
    cut = len(messages) - MAX_HISTORY_MESSAGES
    while cut < len(messages):
        m = messages[cut]
        if m["role"] == "user" and isinstance(m["content"], str):
            return messages[cut:]
        cut += 1
    return messages[-2:]


class ClaudeAgent:
    mode = "claude"

    def __init__(self, store: Store, client: Any | None = None) -> None:
        import anthropic

        self.store = store
        self.client = client or anthropic.Anthropic()

    def _call(self, messages: list) -> Any:
        return self.client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
            output_config={"effort": EFFORT},
            # If a safety classifier declines, the API retries on a fallback model in the same call.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )

    def respond(self, session: Session, user_text: str) -> Reply:
        session.messages.append({"role": "user", "content": user_text})
        session.messages = _trim(session.messages)
        trace: list[dict] = []
        failures = 0
        text = ""

        for _ in range(MAX_STEPS):
            response = self._call(session.messages)
            # Keep the full content (thinking + tool_use blocks), not just text.
            session.messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "refusal":
                text = "Sorry, I can't help with that here. I can connect you with a human agent if you like."
                break
            if response.stop_reason == "pause_turn":
                continue
            tool_calls = [b for b in response.content if b.type == "tool_use"]
            if not tool_calls:
                text = "".join(b.text for b in response.content if b.type == "text").strip()
                break

            results = []
            for call in tool_calls:
                result, is_error = run_tool(self.store, call.name, dict(call.input), session.id)
                trace.append({"tool": call.name, "input": call.input, "output": result, "error": is_error})
                if call.name == "escalate_to_human" and not is_error:
                    session.escalated_ticket = result["ticket_id"]
                failures = failures + 1 if is_error else 0
                results.append({"type": "tool_result", "tool_use_id": call.id,
                                "content": to_text(result), "is_error": is_error})
            session.messages.append({"role": "user", "content": results})

            if failures >= REPEATED_FAILURE_LIMIT and not session.escalated_ticket:
                ticket = self._force_escalation(session, trace, user_text)
                text = (f"I'm having trouble finding that, so I've passed this to a human agent "
                        f"(ticket {ticket['ticket_id']}). They'll reply {ticket['expected_response']}.")
                # Close the turn so the history stays valid for the next message.
                session.messages.append({"role": "assistant", "content": text})
                break
        else:
            text = "Sorry, that took too many steps. Could you rephrase, or ask me to connect you with a person?"
            session.messages.append({"role": "assistant", "content": text})

        session.updated = time.time()
        return Reply(text=text, trace=trace, escalated_ticket=session.escalated_ticket, mode=self.mode)

    def _force_escalation(self, session: Session, trace: list[dict], user_text: str) -> dict:
        args = {"reason": "repeated_failure", "priority": "normal",
                "summary": f"Bot tool calls failed {REPEATED_FAILURE_LIMIT} times in a row. Last customer message: {user_text[:300]}",
                "customer_email": ""}
        result, _ = run_tool(self.store, "escalate_to_human", args, session.id)
        trace.append({"tool": "escalate_to_human", "input": args, "output": result, "error": False,
                      "note": "opened by code guardrail"})
        session.escalated_ticket = result["ticket_id"]
        return result


# --------------------------------------------------------------------------
# Demo mode: runs without an API key so anyone can click around the UI.
# A tiny rule-based planner picks tools; the tools and backend are identical.
# --------------------------------------------------------------------------
ORDER_RE = re.compile(r"\bMM-?\d{5}\b", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
SKU_RE = re.compile(r"\b[A-Z]{2}-\d{4}\b", re.I)


class DemoAgent:
    mode = "demo"

    def __init__(self, store: Store) -> None:
        self.store = store

    def respond(self, session: Session, user_text: str) -> Reply:
        mem = session.__dict__.setdefault("demo_memory", {})
        if m := ORDER_RE.search(user_text):
            mem["order_id"] = m.group(0).upper().replace("MM", "MM-").replace("--", "-")
        if m := EMAIL_RE.search(user_text):
            mem["email"] = m.group(0)
        if m := SKU_RE.search(user_text.replace(mem.get("order_id", "~"), "")):
            mem["sku"] = m.group(0).upper()
        t = user_text.lower()
        trace: list[dict] = []

        def call(name: str, **args: Any) -> tuple[dict, bool]:
            result, err = run_tool(self.store, name, args, session.id)
            trace.append({"tool": name, "input": args, "output": result, "error": err})
            if name == "escalate_to_human" and not err:
                session.escalated_ticket = result["ticket_id"]
            return result, err

        session.messages.append({"role": "user", "content": user_text})
        text = self._plan(t, mem, call)
        session.messages.append({"role": "assistant", "content": text})
        return Reply(text=text, trace=trace, escalated_ticket=session.escalated_ticket, mode=self.mode)

    def _plan(self, t: str, mem: dict, call) -> str:
        if any(w in t for w in ("human", "person", "agent", "angry", "terrible", "ridiculous", "manager", "damaged", "broken", "担当者", "人間")):
            r, _ = call("escalate_to_human", reason="customer_request", priority="high",
                        summary=f"Customer asked for a person. Context: {mem}", customer_email=mem.get("email", ""))
            return f"I've connected you with a human agent: ticket {r['ticket_id']}, reply {r['expected_response']}."
        if "policy" in t or ("return" in t and not mem.get("order_id")):
            cat = next((c for c in ("electronics", "fashion", "home", "food", "digital") if c in t), None)
            r, _ = call("get_return_policy", category=cat)
            lines = [f"{k}: {v['window_days']} days. {v['notes']}" if v["returnable"] else f"{k}: not returnable. {v['notes']}"
                     for k, v in r.items()]
            return "Here is our return policy:\n" + "\n".join(lines)
        if "email" not in mem:
            return "Happy to help! What's the email address on your Mochi Market account?"
        if "order_id" not in mem:
            r, err = call("list_customer_orders", email=mem["email"])
            if err:
                return r["error"] + " Could you double-check the email?"
            lst = "\n".join(f"{o['id']} ({o['placed']}, {o['status']}): {', '.join(o['items'])}" for o in r["orders"])
            return f"I found these orders. Which one do you mean?\n{lst}"
        oid, email = mem["order_id"], mem["email"]
        confirming = mem.get("pending_return") and any(w in t for w in ("yes", "confirm", "go ahead", "はい"))
        if confirming or any(w in t for w in ("return", "refund", "send back", "返品")):
            if "sku" not in mem:
                r, err = call("lookup_order", order_id=oid, email=email)
                if err:
                    return r["error"]
                items = ", ".join(f"{i['name']} ({i['sku']})" for i in r["items"])
                return f"Which item would you like to return? {items}"
            r, err = call("check_return_eligibility", order_id=oid, sku=mem["sku"], email=email)
            if err:
                return r["error"]
            if not r["eligible"]:
                return f"Sorry, {r['item']} can't be returned: {r['reason']}"
            if confirming:
                mem.pop("pending_return", None)
                r2, err = call("create_return_request", order_id=oid, sku=mem["sku"], reason="customer request", email=email)
                return r2["error"] if err else f"Done. Return {r2['return_id']} is open. {r2['next_step']}"
            mem["pending_return"] = True
            return (f"{r['item']} is eligible for return until {r['deadline']}, refund ¥{r['refund_jpy']:,}. "
                    "Reply 'yes, confirm' to open the return.")
        if any(w in t for w in ("where", "track", "ship", "deliver", "late", "配送")):
            r, err = call("track_shipment", order_id=oid, email=email)
            if err:
                return r["error"]
            if "carrier" not in r:
                return r["message"]
            ev = r["latest_event"]
            return (f"{oid} is {r['status']} with {r['carrier']} (tracking {r['tracking_number']}). "
                    f"Latest: {ev['event']} at {ev['location']}, {ev['time']}. Estimated delivery {r['estimated_delivery']}.")
        r, err = call("lookup_order", order_id=oid, email=email)
        if err:
            return r["error"]
        items = ", ".join(f"{i['name']} x{i['qty']}" for i in r["items"])
        return f"Order {oid} ({r['placed']}) is {r['status']}: {items}. Total ¥{r['total_jpy']:,}."


def make_agent(store: Store):
    """Use Claude when credentials exist, otherwise the offline demo planner."""
    if os.environ.get("DEMO_MODE") == "1":
        return DemoAgent(store)
    if any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")):
        return ClaudeAgent(store)
    return DemoAgent(store)
