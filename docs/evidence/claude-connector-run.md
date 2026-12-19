# Claude custom connector: live run

Date: 2026-12-19, server https://lablend.duckdns.org/mcp (EC2, deployed commit `5198a0d`).

## Setup (claude.ai, Customize → Connectors → Add custom connector)

| Field | Value |
|---|---|
| Name | `LabLend` |
| Server URL | `https://lablend.duckdns.org/mcp` |
| Sign-in method | API key (Claude detected it), sent as `Authorization: Bearer` |
| Key | a **read-only** LabLend token for the demo student Nour Adel, created on the Tokens page and copied to the clipboard (never shown, typed or committed) |

Claude's first unauthenticated probe was rejected by the server (`rejected request: missing bearer token`), after
which Claude sent the configured header, ran `initialize` and `tools/list`, and listed the nine tools.

## Prompt and result (Claude Sonnet 5.5 on claude.ai)

Prompt: *"using lablend who am i and which oscilloscopes are available"*

Claude called `whoami` and `search_equipment` and answered: signed in as **Nour Adel, student, read-only access**
("I can look things up, but I can't book or cancel anything"), and listed the three oscilloscopes
(Rigol DS1054Z #1 and #2 in Electronics Lab B-201, Tektronix TBS1052B in B-202), noting that "available" means in
service, not free at a given time. Screenshot: [`claude-connector-chat.jpg`](claude-connector-chat.jpg).

## Server logs (same calls)

MCP server (`docker compose logs mcp`); the caller is a token fingerprint, never the token. `1b96c736` is the
connector's token; the in-app agent (`20c53e86`) and Codex (`9ebc2fa9`) used different tokens.

```text
2026-12-19 13:44:11,483 INFO lablend.mcp: rejected request: missing bearer token path=/mcp
2026-12-19 13:47:34,010 INFO lablend.mcp: tool=whoami caller=1b96c736 status=200 duration_ms=33
2026-12-19 13:47:34,017 INFO lablend.mcp: tool=search_equipment caller=1b96c736 status=200 duration_ms=28
```

The reverse proxy (Caddy) logged 19 requests to `/mcp` with user agent `Claude-User` in the same window
(Anthropic's cloud, not the laptop), which shows the server is publicly reachable on port 443 as the guide requires.
