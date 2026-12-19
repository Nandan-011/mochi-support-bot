from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .store import Store
from .tools import run_tool, to_text

store = Store()
mcp = MCPServer("mochi-market-support",
                instructions="Customer support tools for the Mochi Market demo marketplace (mock data).")


def _run(name: str, **args) -> str:
    result, is_error = run_tool(store, name, args, session_id="mcp")
    if is_error:
        raise ValueError(result["error"])
    return to_text(result)


@mcp.tool()
def lookup_order(order_id: str, email: str) -> str:
    return _run("lookup_order", order_id=order_id, email=email)


@mcp.tool()
def list_customer_orders(email: str) -> str:
    return _run("list_customer_orders", email=email)


@mcp.tool()
def track_shipment(order_id: str, email: str) -> str:
    return _run("track_shipment", order_id=order_id, email=email)


@mcp.tool()
def get_return_policy(category: str = "") -> str:
    return _run("get_return_policy", category=category or None)


@mcp.tool()
def check_return_eligibility(order_id: str, sku: str, email: str) -> str:
    return _run("check_return_eligibility", order_id=order_id, sku=sku, email=email)


@mcp.tool()
def create_return_request(order_id: str, sku: str, reason: str, email: str) -> str:
    return _run("create_return_request", order_id=order_id, sku=sku, reason=reason, email=email)


@mcp.tool()
def escalate_to_human(reason: str, priority: str, summary: str, customer_email: str = "") -> str:
    return _run("escalate_to_human", reason=reason, priority=priority, summary=summary, customer_email=customer_email)


if __name__ == "__main__":
    mcp.run()
