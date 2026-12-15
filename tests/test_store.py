import pytest

from support_bot.store import Forbidden, NotFound, Store
from support_bot.tools import run_tool


@pytest.fixture
def store():
    return Store()


def test_order_lookup_checks_ownership(store):
    o = store.get_order("mm-10001", "AIKO@example.jp")
    assert o["status"] == "delivered" and o["total_jpy"] == 12800 + 4200
    with pytest.raises(Forbidden):
        store.get_order("MM-10001", "kenji@example.jp")
    with pytest.raises(NotFound):
        store.get_order("MM-99999", "aiko@example.jp")


def test_shipment_and_unshipped(store):
    s = store.get_shipment("MM-10004", "kenji@example.jp")
    assert s["carrier"] == "Sagawa Express" and "weather" in s["latest_event"]["event"]
    assert store.get_shipment("MM-10005", "priya@example.com")["message"] == "No shipment yet."


def test_return_rules(store):
    # electronics, delivered 12-04, 14-day window -> open on 12-15
    ok = store.check_return("MM-10001", "EL-1001", "aiko@example.jp")
    assert ok["eligible"] and ok["refund_jpy"] == 12800
    # fashion delivered 11-06, 30 days -> closed 12-06
    assert not store.check_return("MM-10003", "FA-2001", "kenji@example.jp")["eligible"]
    # food never returnable
    assert not store.check_return("MM-10006", "FO-4001", "priya@example.com")["eligible"]
    # not delivered yet
    assert not store.check_return("MM-10004", "HO-3001", "kenji@example.jp")["eligible"]


def test_create_return_once(store):
    r = store.create_return("MM-10001", "EL-1001", "too big", "aiko@example.jp")
    assert r["return_id"] == "RMA-0001"
    with pytest.raises(Forbidden):
        store.create_return("MM-10001", "EL-1001", "again", "aiko@example.jp")


def test_run_tool_wraps_errors(store):
    result, err = run_tool(store, "lookup_order", {"order_id": "MM-10001", "email": "x@y.z"})
    assert err and "No customer" in result["error"]
    result, err = run_tool(store, "lookup_order", {"order_id": "MM-10001"})
    assert err and "Bad arguments" in result["error"]
    result, err = run_tool(store, "escalate_to_human",
                           {"reason": "customer_request", "priority": "urgent", "summary": "s", "customer_email": ""})
    assert not err and result["ticket_id"] == "TKT-0001" and "15 minutes" in result["expected_response"]
