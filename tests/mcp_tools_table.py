"""Prints the MCP server's tools (from tools/list) as a Markdown table.

    DEMO_PASSWORD=... python tests/mcp_tools_table.py APP_URL MCP_URL
"""

import http.cookiejar
import json
import os
import re
import sys
import urllib.parse
import urllib.request

APP, MCP = sys.argv[1].rstrip("/"), sys.argv[2]
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
form = lambda path, f: opener.open(urllib.request.Request(APP + path, urllib.parse.urlencode(f).encode()), timeout=15)
form("/login", {"email": "nour@lablend.test", "password": os.environ["DEMO_PASSWORD"], "next": "/equipment"})
page = form("/tokens", {"name": "tools table", "scope": "read"}).read()   # redirect followed: token shown once
token = re.search(rb"(ll_[A-Za-z0-9_\-]{20,})", page).group(1).decode()

req = urllib.request.Request(MCP, json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(), headers={
    "Content-Type": "application/json", "Accept": "application/json, text/event-stream", "Authorization": f"Bearer {token}"})
tools = json.loads(urllib.request.urlopen(req, timeout=15).read())["result"]["tools"]


def param(name: str, spec: dict, required: list) -> str:
    kind = spec.get("type") or "/".join(s.get("type", "?") for s in spec.get("anyOf", []) if s.get("type") != "null")
    limits = [f"{k}={spec[k]}" for k in ("exclusiveMinimum", "minLength", "maxLength") if k in spec]
    for s in spec.get("anyOf", []):
        limits += [f"{k}={s[k]}" for k in ("minLength", "maxLength") if k in s]
    opt = "" if name in required else "?"
    return f"`{name}{opt}`: {kind}" + (f" ({', '.join(limits)})" if limits else "")


print("| Tool | Access | Inputs (`?` = optional) | Description |")
print("|---|---|---|---|")
for t in tools:
    schema = t["inputSchema"]
    params = "<br>".join(param(n, s, schema.get("required", [])) for n, s in schema.get("properties", {}).items()) or "none"
    access = "read" if t.get("annotations", {}).get("readOnlyHint") else "**write**"
    desc = " ".join(t["description"].split())
    print(f"| `{t['name']}` | {access} | {params} | {desc} |")
