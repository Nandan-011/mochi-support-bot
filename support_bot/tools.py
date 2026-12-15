"""Tool definitions shared by the chat agent and the MCP server.

Each tool has a JSON schema (what Claude sees) and a handler (what runs).
Handlers return plain dicts; errors come back as {"error": ...} so the model
can recover instead of the request crashing.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from .store import Forbidden, NotFound, Store

EMAIL = {"type": "string", "description": "Email address on the customer's account, used to verify ownership."}
ORDER_ID = {"type": "string", "description": "Order number, format MM-12345."}


def _schema(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOLS: list[dict[str, Any]] = [
    {
        "name": "lookup_order",
        "description": "Get one order's status, items, prices and delivery date. Requires the order number and "
                       "the customer's email; the email must match the order's account.",
        "input_schema": _schema({"order_id": ORDER_ID, "email": EMAIL}, ["order_id", "email"]),
    },
    {
        "name": "list_customer_orders",
        "description": "List all orders on a customer's account, newest first. Use when the customer does not "
                       "know their order number.",
        "input_schema": _schema({"email": EMAIL}, ["email"]),
    },
    {
        "name": "track_shipment",
        "description": "Get carrier, tracking number, estimated delivery and scan history for an order.",
        "input_schema": _schema({"order_id": ORDER_ID, "email": EMAIL}, ["order_id", "email"]),
    },
    {
        "name": "get_return_policy",
        "description": "Get the return policy (window in days, conditions) for one product category, or for all "
                       "categories if none is given. Categories: electronics, fashion, home, food, digital.",
        "input_schema": _schema({"category": {"type": "string", "description": "Optional category name."}}, []),
    },
    {
        "name": "check_return_eligibility",
        "description": "Check whether a specific item in an order can be returned today, and the refund amount. "
                       "Always call this before create_return_request.",
        "input_schema": _schema({"order_id": ORDER_ID, "sku": {"type": "string", "description": "Item SKU, e.g. EL-1001."},
                                 "email": EMAIL}, ["order_id", "sku", "email"]),
    },
    {
        "name": "create_return_request",
        "description": "Open a return and email a prepaid label. Only call after check_return_eligibility says "
                       "eligible AND the customer has explicitly confirmed they want to return the item.",
        "input_schema": _schema({"order_id": ORDER_ID, "sku": {"type": "string"},
                                 "reason": {"type": "string", "description": "Customer's reason, in their words."},
                                 "email": EMAIL}, ["order_id", "sku", "reason", "email"]),
    },
    {
        "name": "escalate_to_human",
        "description": "Hand the conversation to a human agent by opening a support ticket. Use when: the customer "
                       "asks for a person; the request needs judgement or an exception to policy (damaged food, "
                       "refund outside the window, payment or account problems); the customer is upset; or you "
                       "are not confident the tools can resolve it. Do not guess instead of escalating.",
        "input_schema": _schema({
            "reason": {"type": "string", "enum": ["customer_request", "policy_exception", "low_confidence",
                                                  "angry_customer", "account_or_payment", "repeated_failure"]},
            "priority": {"type": "string", "enum": ["normal", "high", "urgent"]},
            "summary": {"type": "string", "description": "2-4 sentence handover: who, what they want, what was tried."},
            "customer_email": {"type": "string", "description": "Customer email if known, else empty string."},
        }, ["reason", "priority", "summary", "customer_email"]),
    },
]

TOOL_NAMES = [t["name"] for t in TOOLS]


def make_handlers(store: Store, session_id: str = "mcp") -> dict[str, Callable[..., dict]]:
    return {
        "lookup_order": lambda order_id, email: store.get_order(order_id, email),
        "list_customer_orders": lambda email: {"orders": store.list_orders(email)},
        "track_shipment": lambda order_id, email: store.get_shipment(order_id, email),
        "get_return_policy": lambda category=None: store.return_policy(category or None),
        "check_return_eligibility": lambda order_id, sku, email: store.check_return(order_id, sku, email),
        "create_return_request": lambda order_id, sku, reason, email: store.create_return(order_id, sku, reason, email),
        "escalate_to_human": lambda reason, priority, summary, customer_email: store.create_ticket(
            session_id, priority, reason, summary, customer_email or None),
    }


def run_tool(store: Store, name: str, args: dict, session_id: str = "mcp") -> tuple[dict, bool]:
    """Run a tool by name. Returns (result, is_error)."""
    handlers = make_handlers(store, session_id)
    if name not in handlers:
        return {"error": f"Unknown tool {name}"}, True
    try:
        return handlers[name](**args), False
    except (NotFound, Forbidden) as e:
        return {"error": str(e)}, True
    except TypeError as e:  # wrong/missing arguments
        return {"error": f"Bad arguments for {name}: {e}"}, True


def to_text(result: dict) -> str:
    return json.dumps(result, ensure_ascii=False)
