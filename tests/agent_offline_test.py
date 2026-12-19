"""Offline test of the in-app agent loop (no language-model calls, no cost).

A scripted stand-in replaces the Claude client; everything else is real: the agent
creates the user's token, connects to the MCP server, discovers the tools with
tools/list, calls them, feeds results back and records the events the page shows.

Run inside the app container (it imports the application):
    docker compose exec -T app python - < tests/agent_offline_test.py
"""

import asyncio
import json
import sys
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

from sqlalchemy import select

from lablend import agent
from lablend.db import SessionLocal
from lablend.models import ApiToken, User

ok_all = True


def check(ok: bool, label: str) -> None:
    global ok_all
    ok = bool(ok)
    ok_all &= ok
    print(("PASS " if ok else "FAIL ") + label)


class ScriptedModel:
    """Plays the model's side: search -> check availability -> answer. Records what it was sent."""

    def __init__(self):
        self.requests = []
        self.beta = NS(messages=NS(create=self.create))

    async def create(self, **kw):
        self.requests.append(kw)
        msgs = kw["messages"]
        last = msgs[-1]["content"]
        if isinstance(last, str):                                    # step 1: user asked
            return NS(stop_reason="tool_use", content=[
                NS(type="text", text="Let me look that up."),
                NS(type="tool_use", id="t1", name="search_equipment", input={"query": "oscilloscope"})])
        results = {r["tool_use_id"]: r for r in last}
        if "t1" in results:                                          # step 2: pick the first item, check slot
            found = json.loads(results["t1"]["content"])
            day = (datetime.now() + timedelta(days=30)).replace(hour=10, minute=0)
            self.item = found[0]
            return NS(stop_reason="tool_use", content=[NS(type="tool_use", id="t2", name="check_availability",
                      input={"equipment_id": found[0]["id"], "start": day.strftime("%Y-%m-%dT%H:%M"),
                             "end": (day + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")})])
        avail = json.loads(results["t2"]["content"])                 # step 3: answer
        return NS(stop_reason="end_turn", content=[NS(type="text", text=f"{avail['equipment_name']} free: {avail['available']}")])


async def main():
    model = ScriptedModel()
    agent.PROVIDER, agent._client = "anthropic", model   # this test scripts the Claude loop, whatever the server uses
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "nour@lablend.test"))
    agent.reset(user)

    await agent.ask(user, "Is an oscilloscope free next month on the 10:00-12:00 slot?")
    events = agent.get_events(user)
    for e in events:
        print("   ", e["kind"], e.get("name", ""), (e.get("text") or e.get("args") or "")[:90])

    tool_names = [t["name"] for t in model.requests[0]["tools"]]
    check(len(tool_names) >= 3 and "create_booking" in tool_names, f"tools discovered from MCP: {len(tool_names)}")
    check(all(t["input_schema"].get("type") == "object" for t in model.requests[0]["tools"]), "each tool has its JSON schema")
    calls = [e for e in events if e["kind"] == "tool"]
    check([c["name"] for c in calls] == ["search_equipment", "check_availability"] and all(c["ok"] for c in calls),
          "two chained tool calls ran on the MCP server")
    check(events[-1]["kind"] == "assistant" and "free: True" in events[-1]["text"], "final answer uses the tool results")
    check(len(model.requests) == 3, "loop: 3 model calls (decide, decide, answer)")
    conv = agent._conversations[user.id]
    check([m["role"] for m in conv.messages] == ["user", "assistant", "user", "assistant", "user", "assistant"],
          "API history alternates and ends with the assistant")
    with SessionLocal() as db:
        tok = db.get(ApiToken, conv.token_id)
        check(tok.name == agent.TOKEN_NAME and tok.scope == "write" and tok.revoked_at is None and tok.last_used_at,
              "per-user assistant token created and used")
    agent.reset(user)
    with SessionLocal() as db:
        check(db.get(ApiToken, conv.token_id).revoked_at is not None, "New chat revokes the assistant token")

    # MCP server unreachable -> friendly error, history rolled back
    agent.MCP_URL, saved = "http://mcp:9/mcp", agent.MCP_URL
    await agent.ask(user, "hello")
    agent.MCP_URL = saved
    events = agent.get_events(user)
    check(events[-1]["kind"] == "error" and agent._conversations[user.id].messages == [],
          "MCP outage: error shown, failed turn removed from history")
    agent.reset(user)


asyncio.run(main())
sys.exit(0 if ok_all else 1)
