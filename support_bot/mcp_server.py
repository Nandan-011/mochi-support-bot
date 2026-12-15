"""MCP server exposing the same support tools, so any MCP client
(Claude Desktop, Claude Code, other agents) can use the marketplace backend.

Run:  python -m support_bot.mcp_server        (stdio transport)
"""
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
    """Get one order's status, items, prices and delivery date. The email must match the order's account."""
    return _run("lookup_order", order_id=order_id, email=email)


@mcp.tool()
def list_customer_orders(email: str) -> str:
    """List all orders on a customer's account, newest first."""
    return _run("list_customer_orders", email=email)


@mcp.tool()
def track_shipment(order_id: str, email: str) -> str:
    """Get carrier, tracking number, estimated delivery and scan history for an order."""
    return _run("track_shipment", order_id=order_id, email=email)


@mcp.tool()
def get_return_policy(category: str = "") -> str:
    """Return policy for a category (electronics, fashion, home, food, digital), or all if empty."""
    return _run("get_return_policy", category=category or None)


@mcp.tool()
def check_return_eligibility(order_id: str, sku: str, email: str) -> str:
    """Check whether an item in an order can be returned today, and the refund amount."""
    return _run("check_return_eligibility", order_id=order_id, sku=sku, email=email)


@mcp.tool()
def create_return_request(order_id: str, sku: str, reason: str, email: str) -> str:
    """Open a return and email a prepaid label. Only after eligibility is confirmed and the customer agreed."""
    return _run("create_return_request", order_id=order_id, sku=sku, reason=reason, email=email)


@mcp.tool()
def escalate_to_human(reason: str, priority: str, summary: str, customer_email: str = "") -> str:
    """Open a ticket for a human agent. priority: normal | high | urgent."""
    return _run("escalate_to_human", reason=reason, priority=priority, summary=summary, customer_email=customer_email)


if __name__ == "__main__":
    mcp.run()
