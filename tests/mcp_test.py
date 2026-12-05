"""End-to-end test of the LabLend MCP server (JSON-RPC over Streamable HTTP).

Creates a read token and a write token for a demo student through the web UI,
then checks authentication, tool discovery, read and write tools, scope
enforcement, per-user isolation and input validation.

Usage:
    DEMO_PASSWORD=... python tests/mcp_test.py [APP_URL] [MCP_URL]
    defaults: http://127.0.0.1:8000  http://127.0.0.1:8001/mcp
    on EC2:   https://lablend.duckdns.org  https://lablend.duckdns.org/mcp
"""

import http.cookiejar
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

APP = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
MCP = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8001/mcp"
PASSWORD = os.environ.get("DEMO_PASSWORD") or sys.exit("Set DEMO_PASSWORD (from your .env file)")

results: list[bool] = []


def check(ok: bool, label: str) -> None:
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + label)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def make_token(email: str, scope: str) -> str:
    """Signs in through the web UI and creates an API token; returns it."""
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), NoRedirect())

    def post(path, fields):
        req = urllib.request.Request(APP + path, urllib.parse.urlencode(fields).encode(), method="POST")
        try:
            return opener.open(req, timeout=15).read()
        except urllib.error.HTTPError as e:
            return e.read()

    post("/login", {"email": email, "password": PASSWORD, "next": "/equipment"})
    post("/tokens", {"name": f"mcp-test {scope}", "scope": scope})
    page = opener.open(APP + "/tokens", timeout=15).read()
    m = re.search(rb"(ll_[A-Za-z0-9_\-]{20,})", page)
    if not m:
        sys.exit(f"could not create a {scope} token for {email}")
    return m.group(1).decode()


_id = 0


def rpc(token: str | None, method: str, params: dict | None = None):
    """One JSON-RPC call. Returns (http_status, parsed_body)."""
    global _id
    _id += 1
    body = json.dumps({"jsonrpc": "2.0", "id": _id, "method": method, "params": params or {}}).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(MCP, body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, raw.decode(errors="replace")


def tool(token: str, name: str, args: dict | None = None):
    """Calls a tool. Returns (is_error, structured_or_text)."""
    _, body = rpc(token, "tools/call", {"name": name, "arguments": args or {}})
    res = body.get("result", {}) if isinstance(body, dict) else {}
    text = " ".join(c.get("text", "") for c in res.get("content", []))
    data = res.get("structuredContent")
    if isinstance(data, dict):
        data = data.get("result", data)
    elif not res.get("isError"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = None
    return bool(res.get("isError")), (data if data is not None else text)


def local(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M")


# --- authentication ------------------------------------------------------------
status, body = rpc(None, "tools/list")
check(status == 401, f"request without a token is rejected (HTTP {status})")
status, body = rpc("ll_not-a-real-token-0000000000", "tools/list")
check(status == 401, f"request with an invalid token is rejected (HTTP {status})")

nour_read = make_token("nour@lablend.test", "read")
nour_write = make_token("nour@lablend.test", "write")
omar_write = make_token("omar@lablend.test", "write")

# --- discovery -----------------------------------------------------------------
status, body = rpc(nour_read, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                              "clientInfo": {"name": "mcp_test", "version": "1"}})
check(status == 200 and body["result"]["serverInfo"]["name"] == "LabLend", "initialize: server identifies as LabLend")
status, body = rpc(nour_read, "tools/list")
tools = {t["name"]: t for t in body.get("result", {}).get("tools", [])} if isinstance(body, dict) else {}
check(len(tools) >= 3, f"tools/list returns {len(tools)} tools: {', '.join(sorted(tools))}")
check(all(t.get("description") and t.get("inputSchema", {}).get("type") == "object" for t in tools.values()),
      "every tool has a description and a typed input schema")
reads = [n for n, t in tools.items() if t.get("annotations", {}).get("readOnlyHint")]
writes = [n for n, t in tools.items() if t.get("annotations", {}).get("readOnlyHint") is False]
check(bool(reads) and bool(writes), f"read tools ({len(reads)}) and write tools ({len(writes)}) are marked separately")

# --- read tools ----------------------------------------------------------------
err, me = tool(nour_read, "whoami")
check(not err and me.get("role") == "student" and me.get("scope") == "read", "whoami: acts as the token's own user (student, read)")
err, found = tool(nour_read, "search_equipment", {"query": "arduino"})
check(not err and isinstance(found, list) and len(found) > 0, f"search_equipment finds {len(found) if isinstance(found, list) else 0} item(s)")
item = next(e for e in found if not e["high_value"] and e["status"] == "available")

day = (datetime.now() + timedelta(days=20)).replace(hour=9, minute=0, second=0, microsecond=0)
while day.weekday() >= 5:
    day += timedelta(days=1)
start, end = local(day), local(day + timedelta(hours=1))
err, avail = tool(nour_read, "check_availability", {"equipment_id": item["id"], "start": start, "end": end})
check(not err and avail.get("available") is True, f"check_availability: {item['name']} is free {start}")
err, free = tool(nour_read, "find_free_equipment", {"start": start, "end": end, "query": "arduino"})
check(not err and any(e["id"] == item["id"] for e in free), "find_free_equipment lists it")

# --- scope: read token cannot write ----------------------------------------------
err, msg = tool(nour_read, "create_booking", {"equipment_id": item["id"], "start": start, "end": end})
check(err and "not allowed" in str(msg).lower(), f"read token cannot book: {str(msg)[:70]}")

# --- write tools ---------------------------------------------------------------
err, booking = tool(nour_write, "create_booking", {"equipment_id": item["id"], "start": start, "end": end, "purpose": "MCP test"})
check(not err and booking.get("status") == "approved", f"create_booking: booking #{booking.get('id') if isinstance(booking, dict) else '?'} approved")
err, avail = tool(nour_read, "check_availability", {"equipment_id": item["id"], "start": start, "end": end})
check(not err and avail.get("available") is False, "the slot is now reported as taken")
err, mine = tool(nour_read, "list_my_bookings")
check(not err and any(b["id"] == booking["id"] for b in mine["bookings"]), "list_my_bookings shows the new booking")

# --- per-user isolation --------------------------------------------------------
err, omars = tool(omar_write, "list_my_bookings")
check(not err and all(b["id"] != booking["id"] for b in omars["bookings"]), "another student does not see it")
err, msg = tool(omar_write, "cancel_booking", {"booking_id": booking["id"]})
check(err, f"another student cannot cancel it: {str(msg)[:70]}")
err, w = tool(omar_write, "join_waitlist", {"equipment_id": item["id"], "start": start, "end": end})
check(not err and w.get("position") == 1, "another student can join the waitlist (position 1)")

# --- input validation ----------------------------------------------------------
err, msg = tool(nour_write, "create_booking", {"equipment_id": item["id"], "start": end, "end": start})
check(err and "after" in str(msg), f"end before start is rejected: {str(msg)[:60]}")
err, msg = tool(nour_write, "create_booking", {"equipment_id": item["id"], "start": "next tuesday", "end": end})
check(err, f"a malformed date is rejected: {str(msg)[:60]}")
err, msg = tool(nour_write, "create_booking", {"equipment_id": -5, "start": start, "end": end})
check(err, f"a negative id is rejected by the schema: {str(msg)[:60]}")
err, msg = tool(nour_write, "create_booking", {"equipment_id": item["id"], "start": start, "end": end, "purpose": "x" * 300})
check(err, "a purpose longer than 200 characters is rejected")

# --- clean up ------------------------------------------------------------------
err, cancelled = tool(nour_write, "cancel_booking", {"booking_id": booking["id"]})
check(not err and cancelled.get("status") == "cancelled", "cancel_booking: own booking cancelled")

passed = sum(results)
print(f"\n{passed}/{len(results)} checks passed")
sys.exit(0 if passed == len(results) else 1)
