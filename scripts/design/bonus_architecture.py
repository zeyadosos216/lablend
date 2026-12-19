"""Generates docs/diagrams/bonus-architecture.svg: the AI agent + MCP bonus on its own.

Shows the application, the in-app AI agent, the MCP server, the EC2 / security group /
reverse proxy, the three external clients, and where authentication happens (bonus guide §6).
Run: python scripts/design/bonus_architecture.py
"""
from pathlib import Path

W, H = 1320, 780
INK, TXT, MUT = "#232F3E", "#374151", "#6B7280"
o = []


def esc(s): return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def t(x, y, s, size=11, w=400, fill=TXT, anchor="start"):
    o.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{w}" fill="{fill}" text-anchor="{anchor}">{esc(s)}</text>')


def box(x, y, w, h, fill="#FFFFFF", stroke="#2E73B8", sw=1.6, dash=None, rx=8):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')


def card(x, y, w, h, title, lines, fill="#FFFFFF", stroke="#2E73B8", tc="#1E3A8A", dash=None, red=None):
    box(x, y, w, h, fill, stroke, 1.6, dash)
    top = y + h / 2 - (len(lines) * 15 + 4) / 2 + 9
    t(x + w / 2, top, title, 13, 700, tc, "middle")
    for i, ln in enumerate(lines):
        t(x + w / 2, top + 18 + i * 15, ln, 10.5, 400, "#B91C35" if red and i in red else TXT, "middle")


def arrow(d, color=INK, dash=False):
    m = "a" if color == INK else "ab"
    ds = ' stroke-dasharray="5 4"' if dash else ""
    o.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.7"{ds} marker-end="url(#{m})"/>')


def badge(x, y, s, fill="#B91C35"):
    o.append(f'<circle cx="{x}" cy="{y}" r="11" fill="{fill}"/>')
    t(x, y + 4, s, 10.5, 700, "#FFFFFF", "middle")


def num(x, y, n): badge(x, y, str(n), INK)


# title
t(30, 36, "LabLend bonus: AI agent + MCP server", 22, 700, INK)
t(30, 58, "Same MCP server for the in-app agent, Claude (custom connector) and Codex · red badges A1-A3 = where authentication happens", 12, 400, MUT)

# EC2 + security group
box(398, 96, 690, 500, "none", "#B91C35", 1.8, "7 5", 10)
t(412, 116, "Security group: inbound 443 + 80 anywhere, 22 admin /32 only · 8000 and 8001 are NOT open", 11, 700, "#B91C35")
box(412, 128, 662, 454, "#FFF8F0", "#ED7100", 2, None, 10)
t(426, 148, "EC2 t3.small · Docker Compose · network lablend-net", 12, 700, "#B45309")

# clients
card(30, 150, 240, 110, "Browser: Assistant page", ["student or technician signs in", "session cookie (HTTPS)", "sees every tool call"], "#EEF2FF", "#4F46E5", "#3730A3")
card(30, 330, 240, 100, "Claude (custom connector)", ["URL https://<domain>/mcp", "header Authorization:", "Bearer <LabLend token>"], "#FFFFFF", "#DD6B4F", "#B4411F", "6 4")
card(30, 470, 240, 100, "Codex (MCP client)", ["~/.codex/config.toml: url +", "bearer_token_env_var", "token only in an env variable"], "#FFFFFF", "#059669", "#065F46", "6 4")

# proxy
card(436, 300, 150, 110, "caddy", ["HTTPS :443, Let's Encrypt", "/mcp  → mcp", "everything else → app", "only published service"], "#EAF2FB", "#2E73B8")
t(311, 288, "HTTPS 443", 10.5, 700, INK, "middle")
t(311, 304, "via Internet Gateway", 9.5, 400, MUT, "middle")

# app / db / mcp
card(650, 160, 240, 150, "app (FastAPI)", ["UI + REST API /api/v1", "AI agent tool loop:", "decide → call tool → read → repeat", "token → user, scope, ownership", "127.0.0.1:8000 only"], "#FFFFFF", "#2E73B8", red={3})
card(930, 190, 130, 90, "db", ["PostgreSQL 16", "no published port", "never reached by mcp"], "#FFFFFF", "#2E73B8", red={1})
card(650, 440, 240, 120, "mcp (bonus)", ["FastMCP · Streamable HTTP /mcp", "9 tools: 6 read, 3 write", "valid LabLend token or 401", "input validation · call log", "127.0.0.1:8001 only"], "#FFFFFF", "#2E73B8", "#1E3A8A", "6 4", red={2})

# Claude API (outside)
card(1100, 34, 206, 90, "Model API (in-app agent)", ["deployed: Gemini free tier,", "gemini-3.5-flash-lite (OpenAI-", "compatible) · or Claude API"], "#FFFFFF", "#6B7280", "#374151", "6 4")

# arrows
arrow("M270 205 H340 V335 H436")                    # browser -> caddy
arrow("M270 380 H436")                              # claude -> caddy
arrow("M270 520 H340 V385 H436")                    # codex -> caddy
arrow("M586 330 H614 V235 H650")                    # caddy -> app
arrow("M586 380 H614 V500 H650")                    # caddy -> mcp
arrow("M730 310 V440")                              # app -> mcp (agent)
arrow("M810 440 V310")                              # mcp -> app (REST)
arrow("M890 235 H930")                              # app -> db
arrow("M770 160 V82 H1100", "#6B7280", True)        # app -> model API

num(724, 345, 2); num(816, 345, 3)
t(838, 372, "2  agent → mcp: tools/list + call_tool,", 10.5, 400, TXT)
t(838, 387, "    Bearer = the signed-in user's own token", 10.5, 400, TXT)
t(838, 408, "3  mcp → app REST /api/v1 with the caller's token", 10.5, 400, TXT)
num(344, 322, 1)
num(930, 72, 4); t(946, 74, "agent <-> model", 10.5, 400, MUT)

# auth badges
badge(430, 290, "A3"); badge(884, 170, "A2"); badge(884, 450, "A1")

# legend
t(30, 616, "Where authentication happens", 13, 700, INK)
badge(40, 638, "A1"); t(60, 642, "mcp: every request needs a valid LabLend token (401 otherwise); read-only tokens cannot call write tools", 11)
badge(40, 662, "A2"); t(60, 666, "app API: the token identifies one user; scope (read/write), ownership and validation rules are enforced here, not in the model", 11)
badge(40, 686, "A3"); t(60, 690, "edge: TLS only; the mcp and app ports are not published to the internet, the database is never reachable from mcp or the internet", 11)

t(30, 724, "Flows", 13, 700, INK)
t(30, 744, "1  Browser → Caddy → app: the user chats; the agent loop runs inside the app.   2  App → MCP: tools are discovered at runtime (tools/list), then called.", 11)
t(30, 762, "3  MCP → app API → PostgreSQL, always as the caller.   4  App <-> model API: the model chooses the next tool; Claude and Codex reach the same MCP endpoint through Caddy.", 11)

svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Inter, Segoe UI, Arial, sans-serif">'
       '<defs>'
       '<marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#232F3E"/></marker>'
       '<marker id="ab" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#6B7280"/></marker>'
       '</defs>'
       f'<rect width="{W}" height="{H}" fill="#FFFFFF"/>' + "".join(o) + "</svg>")
out = Path(__file__).resolve().parents[2] / "docs" / "diagrams" / "bonus-architecture.svg"
out.write_text(svg, encoding="utf-8")
print("wrote", out)
