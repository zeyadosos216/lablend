# Codex using the LabLend MCP server

Date: 2026-12-19 (server times in UTC). Server: `https://lablend.duckdns.org/mcp`, deployed commit `66ebb76`.

## Setup

Codex CLI 0.160.1, signed in with a ChatGPT account. The server was passed on the command line with the same two
settings as the README's `config.toml` snippet; the token came only from the `LABLEND_MCP_TOKEN` environment
variable (a **read-only** token for the demo student `nour@lablend.test`) and is not shown here.

```bash
codex exec --skip-git-repo-check -s read-only -m gpt-6.1-terra \
  -c 'mcp_servers.lablend.url="https://lablend.duckdns.org/mcp"' \
  -c 'mcp_servers.lablend.bearer_token_env_var="LABLEND_MCP_TOKEN"' \
  "Using only the lablend MCP server: first call whoami, then search_equipment for 'oscilloscope', then tell me which tools you called, in order, and what you found. Keep it short."
```

## Codex output (unedited)

```text
codex
I'll check the lablend server in the requested order.
mcp: lablend/whoami started
mcp: lablend/whoami (completed)
mcp: lablend/search_equipment started
mcp: lablend/search_equipment (completed)
codex
1. **whoami:** Nour Adel, student, with read-only access.
2. **search_equipment** for "oscilloscope": Found three available units: two Rigol DS1054Zs in Electronics Lab B-201 and one Tektronix TBS1052B in B-202. All require technician approval for bookings.
```

## Server log for the same calls (`docker compose logs mcp`)

The caller is a token fingerprint; the token itself is never logged.

```text
2026-12-19 11:08:36,721 INFO lablend.mcp: tool=whoami caller=9ebc2fa9 status=200 duration_ms=20
2026-12-19 11:08:36,895 INFO lablend.mcp: tool=search_equipment caller=9ebc2fa9 status=200 duration_ms=21
```

## Same day: end-to-end MCP test against the deployed server

`python tests/mcp_test.py https://lablend.duckdns.org https://lablend.duckdns.org/mcp` → **22/22 checks passed**,
including: no token → 401, invalid token → 401, 9 tools listed, read token cannot book, another student cannot
see or cancel a booking, malformed input rejected.
