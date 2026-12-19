# Mochi Market Support Bot

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white&style=flat-square) ![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white&style=flat-square) ![Claude API](https://img.shields.io/badge/Claude%20API-claude--opus--5--5-B85C38?style=flat-square) ![MCP](https://img.shields.io/badge/MCP-server-6B4FBB?style=flat-square) ![Tests](https://img.shields.io/badge/tests-11%20passing-3F7D5A?style=flat-square) ![License](https://img.shields.io/badge/license-MIT-555?style=flat-square)

A customer support agent for a (fictional) Japanese online marketplace. It answers real questions by **calling backend tools**, not by guessing: it looks up orders, tracks shipments, checks return eligibility, opens returns, and hands the conversation to a human when it should.

Built with Python, FastAPI and the Claude API (tool use). The same tools are also published as an **MCP server**, so other AI clients can use them.

![Demo: order tracking, a return and a Japanese question, with the live tool-call trace](docs/demo.gif)

<details><summary>Full-size screenshot</summary>

![Chat on the left, live tool-call trace on the right](docs/screenshot.png)

</details>

## What it shows

| Skill | Where to look |
|---|---|
| Tool use / function calling, written by hand (no framework hiding the loop) | `support_bot/agent.py` → `ClaudeAgent.respond` |
| Tool design: JSON schemas, clear descriptions, errors the model can recover from | `support_bot/tools.py` |
| Human escalation: the model escalates by policy, and code escalates after repeated failures | `escalate_to_human` tool + `REPEATED_FAILURE_LIMIT` guardrail |
| Safe actions: ownership check by email, eligibility check before any return, explicit customer confirmation | `support_bot/store.py`, system prompt |
| Conversation memory across turns | `SessionStore` (in-process; Redis in production) |
| Mock backend API with seeded data (SQLite) | `support_bot/store.py`, `support_bot/data.py`, REST routes in `app.py` |
| MCP server exposing the same tools | `support_bot/mcp_server.py` |
| Bilingual replies (English / 日本語) | system prompt |
| Tests that run the full loop with a fake model, no network needed | `tests/` |

## Architecture

```
Browser (static/index.html)
   │  POST /api/chat {message, session_id}
   ▼
FastAPI (support_bot/app.py)
   │
   ▼
ClaudeAgent.respond()  ── session history (memory) ──┐
   │                                                  │
   │ 1. send history + tool schemas to Claude          │
   │ 2. Claude replies with tool_use blocks            │
   │ 3. run each tool ─────────► tools.py ─► Store (SQLite mock backend)
   │ 4. send all tool_results back in one turn         │   orders · shipments · returns · tickets
   │ 5. repeat until Claude answers in text            │
   ▼                                                  │
reply + tool trace + ticket id ◄──────────────────────┘

MCP client (Claude Desktop, Cursor, …)     ──stdio──► mcp_server.py ─► same tools.py ─► same Store
```

**The loop.** Each customer message is appended to the session history. Claude gets the history and seven tool schemas. When it returns `tool_use` blocks, the agent runs every requested tool, returns all results in a single `tool_result` message (errors are flagged with `is_error` so the model can ask the customer to fix a typo instead of crashing), and calls Claude again. It stops when Claude answers in text, with a hard cap of 8 steps.

**Escalation.** Two layers. The prompt and the tool description tell the model to escalate when the customer asks for a person, is upset, needs a policy exception, or the model is not confident. Independently, if three tool calls fail in a row, the code opens a ticket itself. A model that is confused cannot loop forever.

**Safety on actions.** Every order tool needs the order number *and* the account email, and the backend rejects mismatches. `create_return_request` re-checks eligibility server side, so even a wrong tool call cannot open an invalid return.

**Why this stack.** Python because it's the language most AI teams use for LLM services; FastAPI for a small typed HTTP layer; the official `anthropic` SDK with a hand-written loop so the tool-use mechanics are visible; SQLite in memory as a stand-in for real order and logistics services; plain HTML/JS for the UI so there is no build step. The tool layer is separate from both the chat agent and the MCP server, so the same backend serves both.

## Run it

```bash
pip install -r requirements.txt

# With Claude (real tool use):
cp .env.example .env                     # paste your key into .env (git-ignored)
uvicorn support_bot.app:app --reload
# open http://localhost:8000
```

No API key? It still runs: the app switches to **demo mode**, where a small rule-based planner drives the same tools and backend, so the UI and tool trace work for anyone.

```bash
DEMO_MODE=1 uvicorn support_bot.app:app
```

Settings: `CLAUDE_MODEL` (default `claude-opus-5-5`), `CLAUDE_EFFORT` (default `low`, enough for support chat).

### Try these

Demo accounts: `aiko@example.jp`, `kenji@example.jp`, `priya@example.com`, `yuki@example.jp`.

- "Where is my order MM-10002? My email is aiko@example.jp"
- "I want to return the earbuds from MM-10001" → checks the 14-day electronics window, quotes ¥12,800, waits for "yes"
- "My order MM-10004 is late, email kenji@example.jp" → weather delay on the Sanyo route
- "The matcha from MM-10006 arrived damaged" → food is non-returnable, so it escalates for a photo review
- "注文MM-10008の状況を教えて。メールはyuki@example.jp" → answers in Japanese

### MCP server

```bash
python -m support_bot.mcp_server     # stdio
```

Claude Desktop config:

```json
{ "mcpServers": { "mochi-support": { "command": "python", "args": ["-m", "support_bot.mcp_server"], "cwd": "/path/to/mochi-support" } } }
```

### Tests

```bash
pytest -q
```

The agent tests use a scripted fake Claude client, so they check the real loop (tool_result ids, memory across turns, the escalation guardrail, refusal handling) without network or cost.

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/chat` | `{message, session_id?}` → `{reply, trace, escalated_ticket, session_id}` |
| GET | `/api/orders/{id}?email=` | Mock order service |
| GET | `/api/orders/{id}/shipment?email=` | Mock logistics service |
| GET | `/api/policy/returns?category=` | Return policy |
| GET | `/api/admin/tickets`, `/api/admin/returns` | What the bot created |

## Next steps

- Persist sessions and tickets in Redis/Postgres
- Stream replies token by token
- An eval set of real support conversations to measure resolution and escalation accuracy
- RAG over a help-centre FAQ for questions outside the tools

All data is fictional. Mochi Market is not a real company.
