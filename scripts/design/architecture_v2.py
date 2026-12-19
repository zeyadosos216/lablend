"""Generates docs/diagrams/architecture-v2.svg: the architecture as deployed and tested.

Same visual language as architecture-v1 (Milestone A). Run: python scripts/design/architecture_v2.py
"""

from pathlib import Path

W, H = 1280, 1004
INK, TXT, MUT = "#232F3E", "#374151", "#6B7280"
out: list[str] = []


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text(x, y, s, size=11, weight=400, fill=TXT, anchor="start", italic=False, cls=""):
    out.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"'
               f'{" font-style=\"italic\"" if italic else ""}{f" class=\"{cls}\"" if cls else ""}>{esc(s)}</text>')


def box(x, y, w, h, fill, stroke, sw=1.5, dash=None, rx=6):
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"'
               f'{f" stroke-dasharray=\"{dash}\"" if dash else ""}/>')


def card(x, y, w, h, title, lines, fill="#FFFFFF", stroke="#2E73B8", tcol="#1E3A8A", dash=None, size=13, line_cols=None):
    box(x, y, w, h, fill, stroke, 1.5, dash, 8 if fill != "#FFFFFF" else 6)
    cx = x + w / 2
    top = y + h / 2 - (len(lines) * 15 + 4) / 2 + 9
    text(cx, top, title, size, 700, tcol, "middle")
    for i, ln in enumerate(lines):
        text(cx, top + 18 + i * 15, ln, 10.5, 400, (line_cols or {}).get(i, TXT), "middle")


def arrow(d, color=INK, dash=False, sw=1.6):
    m = "arr" if color == INK else ("arrr" if color == "#DD344C" else "arrg")
    out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"'
               f'{" stroke-dasharray=\"5 4\"" if dash else ""} marker-end="url(#{m})"/>')


def num(x, y, n):
    out.append(f'<circle cx="{x}" cy="{y}" r="8" fill="{INK}"/>')
    text(x, y + 3.5, str(n), 10, 700, "#FFFFFF", "middle")


def auth(x, y, label):
    out.append(f'<rect x="{x - 13}" y="{y - 8}" width="26" height="16" rx="8" fill="#B91C35"/>')
    text(x, y + 3.5, label, 9.5, 700, "#FFFFFF", "middle")


def label(x, y, s, fill=TXT, size=10):
    text(x, y, s, size, 400, fill, cls="lbl")


# ----------------------------------------------------------------------------- frame
text(20, 30, "LabLend — AWS architecture as deployed and tested", 19, 700, INK)
text(20, 50, "Region us-east-1 (AWS Academy Learner Lab) · numbered arrows = data flows ①–⑥ (key below) · red badges A1–A4 = where authentication happens", 11.5, 400, MUT)
out.append('<g transform="translate(0,54)">')

# left column: outside AWS
card(20, 110, 180, 58, "DuckDNS (DNS)", ["lablend.duckdns.org → Elastic IP"], "#F3F4F6", MUT, INK)
card(20, 212, 180, 68, "Students & Technicians", ["browser / phone (QR scan)", "sign in: session cookie"], "#EEF2FF", "#4F46E5", INK)
card(20, 300, 180, 90, "AI clients (bonus)", ["Claude: custom connector", "Codex: MCP client", "Bearer <LabLend API token>"], "#FFFFFF", MUT, INK, "6 4", line_cols={2: MUT})
card(20, 420, 180, 62, "Claude API (Anthropic)", ["model for the in-app agent", "claude-opus-5-5"], "#FFFFFF", MUT, INK, "6 4")
card(20, 515, 180, 62, "Admin laptop", ["SSH + AWS CLI scripts", "admin IP /32 only"], "#F3F4F6", MUT, INK)

# legend
ly = 610
text(20, ly, "Legend", 12, 700, INK)
out.append(f'<line x1="20" y1="{ly + 18}" x2="58" y2="{ly + 18}" stroke="{INK}" stroke-width="1.6" marker-end="url(#arr)"/>')
text(66, ly + 22, "request / data flow", 10.5)
out.append(f'<line x1="20" y1="{ly + 38}" x2="58" y2="{ly + 38}" stroke="{MUT}" stroke-width="1.4" stroke-dasharray="5 4" marker-end="url(#arrg)"/>')
text(66, ly + 42, "admin / DNS / external API", 10.5)
box(20, ly + 51, 38, 15, "none", "#2E73B8", 1.2, "5 3", 2)
text(66, ly + 63, "bonus component", 10.5)
auth(33, ly + 82, "A1")
text(66, ly + 86, "app: session or API token;", 10.5)
text(66, ly + 99, "role, scope, ownership checks", 10.5, fill=MUT)
auth(33, ly + 116, "A2")
text(66, ly + 120, "mcp: Bearer token or 401", 10.5)
auth(33, ly + 137, "A3")
text(66, ly + 141, "S3: LabRole only; users get", 10.5)
text(66, ly + 154, "5-min presigned URLs", 10.5, fill=MUT)
auth(33, ly + 171, "A4")
text(66, ly + 175, "SSH key + SG source /32", 10.5)

# AWS cloud
box(230, 10, 1030, 790, "none", INK, 1.5, rx=10)
text(246, 32, "AWS Cloud · us-east-1", 13, 700, INK)

# VPC
box(300, 60, 632, 720, "none", "#8C4FFF", 1.8, rx=8)
text(314, 82, "VPC lablend-vpc · 10.0.0.0/16", 13, 700, "#8C4FFF")

# public subnet
box(320, 96, 592, 470, "#F2F8E6", "#7AA116", 1.5)
text(332, 114, "Public subnet 10.0.1.0/24 · us-east-1a · route 0.0.0.0/0 → IGW", 12, 700, "#4D6B0E")

# security group
box(338, 126, 556, 338, "none", "#DD344C", 1.5, "7 4")
text(372, 144, "Security group lablend-web-sg · in: 443, 80 any · 22 admin /32 only · nothing else", 11, 700, "#B91C35")
auth(354, 140, "A4")

# EC2
box(356, 158, 520, 296, "#FFF5EB", "#ED7100", 1.8)
text(370, 178, "EC2 t3.small · Amazon Linux 2023 · IMDSv2 (hop limit 2) · Docker Compose", 12.5, 700, "#B45309")

card(372, 210, 140, 72, "caddy", ["TLS · Let's Encrypt", "/mcp → mcp, else → app", "publishes 80 / 443"])
card(548, 210, 150, 72, "app (FastAPI)", ["UI · REST API /api/v1", "AI agent tool loop", "127.0.0.1:8000 only"], line_cols={2: "#B91C35"})
card(730, 210, 130, 72, "db", ["PostgreSQL 16", "no published port"], line_cols={1: "#B91C35"})
card(548, 320, 150, 72, "mcp (bonus)", ["FastMCP · Streamable HTTP", "9 tools (6 read, 3 write)", "127.0.0.1:8001 only"], dash="5 3", line_cols={2: "#B91C35"})
card(730, 320, 130, 72, "backup", ["pg_dump every 24 h", "+ after each start", "verified, → S3"])
text(372, 440, "Compose network lablend-net: containers reach each other by service name (app, db, mcp)", 10.5, italic=True, fill=MUT)
auth(684, 212, "A1")
auth(684, 322, "A2")

arrow("M512,246 H546"); num(529, 236, 1)
arrow("M698,246 H728")
arrow("M442,282 V356 H546"); label(450, 350, "/mcp"); num(442, 318, 4)
arrow("M623,320 V284"); label(629, 306, "REST with the caller's token", size=9.5)
arrow("M795,320 V284")
# db files -> EBS (bind mount)
arrow("M860,240 H868 V490"); label(808, 484, "bind mount")

# EBS
card(560, 490, 330, 62, "Amazon EBS gp3 10 GiB → /data", ["Postgres files · Caddy certificates", "separate volume, DeleteOnTermination = false"], "#FFF5EB", "#ED7100", "#B45309")
text(332, 520, "root volume:", 10.5, fill=MUT)
text(332, 534, "gp3 8 GiB (OS + images)", 10.5, fill=MUT)

# IGW + Elastic IP
box(240, 224, 44, 44, "#8C4FFF", "#8C4FFF", 1, rx=4)
text(262, 250, "IGW", 11, 700, "#FFFFFF", "middle")
label(238, 210, "Elastic IP", "#5B21B6", 9.5)
label(238, 198, "54.225.66.187", "#5B21B6", 9.5)

# private subnet
box(320, 590, 592, 170, "#EAF3FB", "#147EBA", 1.5, "7 4")
text(332, 610, "Private subnet 10.0.2.0/24 · us-east-1a · local route only (no IGW, no NAT Gateway)", 12, 700, "#0B5A8A")
text(616, 652, "Created and documented as the internal tier; nothing runs here yet.", 11.5, anchor="middle")
text(616, 672, "Next step for a production version: move PostgreSQL to RDS or a", 11.5, anchor="middle")
text(616, 690, "second EC2 instance here, reachable only from lablend-web-sg.", 11.5, anchor="middle")
text(616, 716, "No NAT Gateway: nothing needs outbound access (saves ≈ $33/month).", 11.5, anchor="middle", fill=MUT)

# right column: regional services
card(960, 96, 280, 150, "Amazon S3 bucket", ["lablend-photos-<account-id>", "Block Public Access · Versioning · SSE-S3",
     "bucket policy: HTTPS only", "equipment/<id>/condition: photo versions", "reports/ (expire 30 d) · backups/ (14 d)"],
     "#F2F8E6", "#7AA116", "#4D6B0E")
auth(976, 106, "A3")
card(960, 284, 280, 80, "IAM · LabInstanceProfile (LabRole)", ["temporary credentials via IMDSv2", "no access keys in code, image or Git",
     "iam:CreateUser denied (LabRole is broad)"], "#FDECEF", "#DD344C", "#B91C35")
card(960, 400, 280, 62, "EBS snapshots", ["incremental · restored to a new volume", "and checked (data identical)"], "#FFF5EB", "#ED7100", "#B45309")
card(960, 498, 280, 80, "Monitoring & logs", ["EC2 status checks · CloudWatch metrics", "container health checks + restart policy",
     "Caddy JSON access logs · docker logs"], "#FCE7F3", "#BE185D", "#9D174D")

# ----------------------------------------------------------------------------- cross-boundary flows
arrow("M200,246 H238", sw=1.8); num(219, 262, 1)
arrow("M284,246 H370", sw=1.8); label(300, 240, ":443")
arrow("M110,210 V170", MUT, dash=True); label(116, 196, "DNS lookup", MUT)
arrow("M200,345 H252 V270", MUT, dash=True); num(226, 345, 4)
arrow("M262,270 V451 H202", MUT, dash=True); num(262, 400, 6); label(268, 440, "HTTPS out", MUT)
arrow("M200,546 H274 V270", MUT, dash=True); label(206, 540, "SSH :22", MUT)
# app <-> S3 (instance role)
arrow("M876,184 H958"); num(890, 196, 2); label(902, 178, "put / get", size=9.5)
# backup -> S3 backups/
arrow("M860,372 H940 V236 H958"); num(940, 300, 3)
# IAM -> EC2
arrow("M958,324 H878", "#DD344C"); label(884, 318, "role", "#B91C35")
# EBS -> snapshots
arrow("M890,521 H930 V431 H958"); label(896, 514, "snapshot", size=9.5)
# S3 -> users: presigned download
arrow("M1100,96 V48 H215 V224 H202", "#7AA116", sw=1.6); num(660, 48, 5)
label(678, 44, "download straight from S3 with a 5-minute presigned URL (HTTPS)", "#4D6B0E")

out.append("</g>")

# ----------------------------------------------------------------------------- flow key
ky = 874
box(20, ky, 1240, 116, "#F9FAFB", "#E5E7EB", 1, rx=8)
text(36, ky + 24, "Data flows", 12.5, 700, INK)
flows = [
    "User → HTTPS :443 → Caddy → app → PostgreSQL: search, book, approve, return (A1)",
    "app → S3 with the instance role: condition photos (one versioned object per item), CSV reports (A3)",
    "backup → S3 backups/: verified pg_dump every 24 h and after each start; restore tested",
    "Claude / Codex → HTTPS /mcp → mcp (A2) → app REST API with the caller's own token (A1)",
    "User downloads a photo or report directly from S3 through a presigned URL valid for 5 minutes",
    "In-app agent → Claude API; tools are discovered from the mcp server at runtime (bonus)",
]
for i, f in enumerate(flows):
    col, row = divmod(i, 3)
    x, y = 46 + col * 620, ky + 50 + row * 24
    out.append(f'<circle cx="{x}" cy="{y - 4}" r="8" fill="{INK}"/>')
    text(x, y - 0.5, str(i + 1), 10, 700, "#FFFFFF", "middle")
    text(x + 16, y, f, 11)

svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Segoe UI, Helvetica, Arial, sans-serif">
  <defs>
    <style>.lbl{{paint-order:stroke;stroke:#FFFFFF;stroke-width:4px;stroke-linejoin:round}}</style>
    <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker>
    <marker id="arrg" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{MUT}"/></marker>
    <marker id="arrr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#DD344C"/></marker>
  </defs>
  <rect width="{W}" height="{H}" fill="#FFFFFF"/>
  {chr(10).join("  " + o for o in out)}
</svg>
'''
path = Path(__file__).resolve().parents[2] / "docs" / "diagrams" / "architecture-v2.svg"
path.write_text(svg, encoding="utf-8")
print("wrote", path)
