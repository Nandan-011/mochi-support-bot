"""Tests for the tool-use loop using a fake Claude client (no network)."""
from types import SimpleNamespace as NS

from support_bot.agent import ClaudeAgent, DemoAgent, SessionStore
from support_bot.store import Store


def tool_use(id, name, **inp):
    return NS(type="tool_use", id=id, name=name, input=inp)


def text(t):
    return NS(type="text", text=t)


class FakeClient:
    """Returns scripted responses and records every request."""

    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **kw):
        self.calls.append({**kw, "messages": list(kw["messages"])})
        content, stop = self.script.pop(0)
        return NS(content=content, stop_reason=stop)


def test_loop_runs_tools_and_keeps_memory():
    store = Store()
    client = FakeClient([
        ([tool_use("t1", "track_shipment", order_id="MM-10002", email="aiko@example.jp")], "tool_use"),
        ([text("It's with Japan Post, arriving 17 Dec.")], "end_turn"),
        ([tool_use("t2", "lookup_order", order_id="MM-10002", email="aiko@example.jp")], "tool_use"),
        ([text("It's 2 x Uji Matcha.")], "end_turn"),
    ])
    agent, sessions = ClaudeAgent(store, client), SessionStore()
    s = sessions.get(None)

    r1 = agent.respond(s, "Where is MM-10002? aiko@example.jp")
    assert r1.text.startswith("It's with Japan Post")
    assert r1.trace[0]["output"]["carrier"] == "Japan Post"
    # tool result went back to Claude with the matching id
    sent = client.calls[1]["messages"][-1]["content"][0]
    assert sent["type"] == "tool_result" and sent["tool_use_id"] == "t1" and not sent["is_error"]

    r2 = agent.respond(sessions.get(s.id), "What was in it?")
    assert "Matcha" in r2.text
    # second turn still sees the first question (conversation memory)
    first_user = client.calls[2]["messages"][0]
    assert first_user == {"role": "user", "content": "Where is MM-10002? aiko@example.jp"}
    assert client.calls[0]["tools"] and client.calls[0]["model"]


def test_guardrail_escalates_after_repeated_failures():
    store = Store()
    bad = lambda i: ([tool_use(f"b{i}", "lookup_order", order_id="MM-00000", email="aiko@example.jp")], "tool_use")
    agent = ClaudeAgent(store, FakeClient([bad(1), bad(2), bad(3)]))
    s = SessionStore().get(None)
    r = agent.respond(s, "find my order")
    assert r.escalated_ticket == "TKT-0001"
    assert r.trace[-1]["note"] == "opened by code guardrail"
    assert s.messages[-1]["role"] == "assistant"  # history left valid


def test_refusal_is_handled():
    agent = ClaudeAgent(Store(), FakeClient([([], "refusal")]))
    r = agent.respond(SessionStore().get(None), "hi")
    assert "human agent" in r.text


def test_demo_agent_flow():
    store = Store()
    agent, s = DemoAgent(store), SessionStore().get(None)
    r = agent.respond(s, "I want to return EL-1001 from MM-10001, email aiko@example.jp")
    assert "eligible" in r.text and r.trace[-1]["tool"] == "check_return_eligibility"
    r = agent.respond(s, "yes, confirm")
    assert "RMA-0001" in r.text
    r = agent.respond(s, "I want a human")
    assert r.escalated_ticket == "TKT-0001"
