import os

os.environ["DEMO_MODE"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from support_bot.app import app  # noqa: E402

client = TestClient(app)


def test_chat_endpoint_and_mock_api():
    assert client.get("/").status_code == 200
    r = client.post("/api/chat", json={"message": "where is MM-10002, aiko@example.jp"}).json()
    assert r["mode"] == "demo" and "Japan Post" in r["reply"] and r["session_id"]
    assert client.get("/api/orders/MM-10001", params={"email": "kenji@example.jp"}).status_code == 403
    assert client.get("/api/policy/returns", params={"category": "food"}).json()["food"]["returnable"] is False


def test_mcp_server_lists_same_tools():
    import asyncio

    from support_bot.mcp_server import mcp
    from support_bot.tools import TOOL_NAMES

    tools = asyncio.run(mcp.list_tools())
    assert sorted(t.name for t in tools) == sorted(TOOL_NAMES)
