"""Offline test of the in-app agent loop on the OpenAI-compatible provider (no model calls, no cost).

Same idea as agent_offline_test.py: a scripted stand-in replaces the Chat Completions API;
everything else is real (the user's token, the MCP server, tools/list, tool calls).

Run inside the app container (it imports the application):
    docker compose exec -T app python - < tests/agent_openai_offline_test.py
"""

import asyncio
import json
import sys
from datetime import datetime, timedelta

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


def walk(node):
    """Every dict inside a JSON schema."""
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v)


class ScriptedChat:
    """Plays the model's side in Chat Completions format: search -> check availability -> answer."""

    def __init__(self):
        self.requests = []

    async def __call__(self, messages, tools):
        self.requests.append({"messages": messages, "tools": tools})
        last = messages[-1]
        if last["role"] == "user":                                   # step 1: user asked
            return {"choices": [{"finish_reason": "tool_calls", "message": {"role": "assistant", "content": "Let me look.",
                    "tool_calls": [{"id": "c1", "type": "function", "function": {
                        "name": "search_equipment", "arguments": json.dumps({"query": "oscilloscope"})}}]}}]}
        results = {m["tool_call_id"]: m for m in messages if m["role"] == "tool"}
        if "c2" not in results:                                      # step 2: pick the first item, check slot
            found = json.loads(results["c1"]["content"])
            day = (datetime.now() + timedelta(days=30)).replace(hour=10, minute=0)
            args = {"equipment_id": found[0]["id"], "start": day.strftime("%Y-%m-%dT%H:%M"),
                    "end": (day + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")}
            return {"choices": [{"finish_reason": "tool_calls", "message": {"role": "assistant", "content": None,
                    "tool_calls": [{"id": "c2", "type": "function", "function": {
                        "name": "check_availability", "arguments": json.dumps(args)}}]}}]}
        avail = json.loads(results["c2"]["content"])                 # step 3: answer
        return {"choices": [{"finish_reason": "stop", "message": {"role": "assistant",
                "content": f"{avail['equipment_name']} free: {avail['available']}"}}]}


async def main():
    chat = ScriptedChat()
    agent.PROVIDER, agent._chat = "openai", chat
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "nour@lablend.test"))
    agent.reset(user)

    await agent.ask(user, "Is an oscilloscope free next month on the 10:00-12:00 slot?")
    events = agent.get_events(user)
    for e in events:
        print("   ", e["kind"], e.get("name", ""), (e.get("text") or e.get("args") or "")[:90])

    tools = chat.requests[0]["tools"]
    names = [t["function"]["name"] for t in tools]
    check(len(names) >= 3 and "create_booking" in names, f"tools discovered from MCP, sent as functions: {len(names)}")
    check(all(t["type"] == "function" and t["function"]["parameters"].get("type") == "object" for t in tools),
          "each function has its JSON schema")
    nodes = [n for t in tools for n in walk(t["function"]["parameters"])]
    check(not any("anyOf" in n or "title" in n or "$schema" in n for n in nodes),
          "schemas simplified for OpenAI-compatible APIs (no anyOf/title/$schema)")
    check(chat.requests[0]["messages"][0]["role"] == "system", "system prompt sent as the first message")
    calls = [e for e in events if e["kind"] == "tool"]
    check([c["name"] for c in calls] == ["search_equipment", "check_availability"] and all(c["ok"] for c in calls),
          "two chained tool calls ran on the MCP server")
    check(events[-1]["kind"] == "assistant" and "free: True" in events[-1]["text"], "final answer uses the tool results")
    check(len(chat.requests) == 3, "loop: 3 model calls (decide, decide, answer)")
    conv = agent._conversations[user.id]
    check([m["role"] for m in conv.messages] == ["user", "assistant", "tool", "assistant", "tool", "assistant"],
          "history in Chat Completions order (tool results as role 'tool')")
    with SessionLocal() as db:
        tok = db.get(ApiToken, conv.token_id)
        check(tok.scope == "write" and tok.revoked_at is None and tok.last_used_at, "per-user assistant token used")
    agent.reset(user)

    # Model API failure -> friendly error, failed turn removed from history
    async def failing(messages, tools):
        raise agent.ModelError("The assistant is busy right now (free-tier rate limit). Please try again in a minute.")
    agent._chat = failing
    await agent.ask(user, "hello")
    events = agent.get_events(user)
    check(events[-1]["kind"] == "error" and "rate limit" in events[-1]["text"] and agent._conversations[user.id].messages == [],
          "rate limit: error shown, failed turn removed from history")
    agent.reset(user)


asyncio.run(main())
sys.exit(0 if ok_all else 1)
