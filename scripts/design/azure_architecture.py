"""Generates docs/diagrams/azure-architecture.svg: the LabLend deployment on Microsoft Azure (bonus 2).

Shows the resource group, VNet with public/private subnets and their NSGs, the VM with the same
Docker Compose stack as on EC2, the managed data disk with its snapshot/restore, Blob Storage with
SAS, and the managed identity's RBAC (allowed and denied). Red badges = where access is checked.
Run: python scripts/design/azure_architecture.py   (then export PNG, see README "Diagrams")
"""
from pathlib import Path

W, H = 1320, 820
INK, TXT, MUT, AZ, RED, GRN = "#232F3E", "#374151", "#6B7280", "#0078D4", "#B91C35", "#047857"
o = []


def esc(s): return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def t(x, y, s, size=11, w=400, fill=TXT, anchor="start", rot=None):
    r = f' transform="rotate({rot} {x} {y})"' if rot else ""
    o.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{w}" fill="{fill}" text-anchor="{anchor}"{r}>{esc(s)}</text>')


def box(x, y, w, h, fill="#FFFFFF", stroke=AZ, sw=1.6, dash=None, rx=8):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')


def card(x, y, w, h, title, lines, fill="#FFFFFF", stroke=AZ, tc="#004E8C", dash=None, red=None, green=None):
    box(x, y, w, h, fill, stroke, 1.6, dash)
    top = y + h / 2 - (len(lines) * 15 + 4) / 2 + 9
    t(x + w / 2, top, title, 12.5, 700, tc, "middle")
    for i, ln in enumerate(lines):
        c = RED if red and i in red else GRN if green and i in green else TXT
        t(x + w / 2, top + 18 + i * 15, ln, 10.5, 400, c, "middle")


def arrow(d, color=INK, dash=False, label=None):
    m = {INK: "a", MUT: "ab", RED: "ar", GRN: "ag"}[color]
    ds = ' stroke-dasharray="5 4"' if dash else ""
    o.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.7"{ds} marker-end="url(#{m})"/>')


def badge(x, y, s, fill=RED):
    o.append(f'<circle cx="{x}" cy="{y}" r="11" fill="{fill}"/>')
    t(x, y + 4, s, 10.5, 700, "#FFFFFF", "middle")


# title
t(30, 36, "LabLend on Microsoft Azure (bonus 2)", 22, 700, INK)
t(30, 58, "Same images, Compose stack and app code as on AWS; Azure-specific: storage backend, identity, disk and network · red badges Z1-Z4 = where access is checked", 12, 400, MUT)

# subscription / resource group
box(300, 80, 990, 560, "none", MUT, 1.4, "7 5", 10)
t(314, 100, "Subscription: Azure for Students · resource group lablend-rg · region denmarkeast (policy allows 5 EU regions)", 11, 700, MUT)

# VNet
box(314, 112, 640, 516, "#F3F8FD", AZ, 2, None, 10)
t(328, 132, "VNet lablend-vnet 10.20.0.0/16", 12, 700, "#004E8C")

# public subnet + NSG
box(328, 142, 612, 330, "none", RED, 1.8, "7 5", 8)
t(358, 160, "Public subnet 10.20.1.0/24 · NSG lablend-web-nsg: 443, 80 from Internet; 22 from admin /32; DenyAllInBound", 10.5, 700, RED)
box(342, 170, 584, 290, "#FFFFFF", "#5C2D91", 1.8, None, 8)
t(356, 190, "VM lablend-vm · Ubuntu 24.04 · Standard_B2s · Docker Compose · system-assigned managed identity", 11.5, 700, "#5C2D91")
t(356, 206, "public IP (static) + DNS name lablend-<id>.denmarkeast.cloudapp.azure.com", 10.5, 400, MUT)

card(356, 222, 130, 104, "caddy", ["HTTPS :443", "Let's Encrypt for", "the Azure DNS name", "only public service"], "#EAF2FB")
card(512, 222, 180, 104, "app (FastAPI)", ["STORAGE_BACKEND=azure", "AzureBlobStorage class", "127.0.0.1:8000 only", "user-delegation SAS"], "#FFFFFF")
card(718, 222, 190, 104, "mcp (bonus 1)", ["same MCP server", "Bearer token or 401", "127.0.0.1:8001 only"], "#FFFFFF", dash="6 4")
card(512, 346, 180, 96, "db", ["PostgreSQL 16", "no published port", "data on /data/postgres"], "#FFFFFF", red={1})
card(718, 346, 190, 96, "OS disk", ["image + Docker only", "no application data", "(replaceable)"], "#F9FAFB", "#9CA3AF", "#4B5563")
arrow("M486 274 H512")
arrow("M692 274 H718")
arrow("M602 326 V346")

# private subnet
box(328, 486, 612, 128, "none", "#9CA3AF", 1.6, "7 5", 8)
t(340, 504, "Private subnet 10.20.2.0/24 · NSG lablend-private-nsg · default outbound access OFF", 10.5, 700, "#4B5563")
t(340, 524, "Reserved for a database VM without a public IP (the optional extension of the AWS brief).", 10.5, 400, TXT)
t(340, 541, "Reachable only from inside the VNet; nothing can reach the internet from here.", 10.5, 400, TXT)
t(340, 558, "Empty in this deployment: one VM keeps cost at ~$1.2/day and mirrors the EC2 design.", 10.5, 400, MUT)

# managed disk + snapshot
card(980, 140, 290, 92, "Managed disk lablend-data", ["16 GiB StandardSSD · LUN 0 · ext4 at /data", "PostgreSQL files + Caddy certificates", "survives container and VM recreation"], "#FFFFFF", "#5C2D91", "#5C2D91")
card(980, 252, 290, 92, "Snapshot (incremental)", ["CHECKPOINT + fsfreeze, then snapshot", "→ new disk → LUN 1 → scratch PostgreSQL", "restored copy = snapshot point in time"], "#FFFFFF", "#5C2D91", "#5C2D91", dash="6 4")
arrow("M926 300 H955 V186 H980")
t(968, 180, "/data", 10, 700, "#5C2D91", "middle")
arrow("M1125 232 V252", "#232F3E", True)

# storage account
box(980, 366, 290, 262, "#FFFFFF", GRN, 1.8, None, 8)
t(1125, 388, "Storage account lablenda360154e", 12.5, 700, "#065F46", "middle")
t(1125, 404, "no public access · shared-key auth OFF", 10.5, 400, TXT, "middle")
t(1125, 419, "blob versioning + 7-day soft delete", 10.5, 400, TXT, "middle")
card(996, 434, 258, 78, "container photos", ["condition photos + reports", "VM identity: Blob Data Contributor", "older versions kept on overwrite"], "#ECFDF5", GRN, "#065F46", green={1})
card(996, 528, 258, 84, "container admin-only", ["VM identity: no role", "list/read → 403", "AuthorizationPermissionMismatch"], "#FFF5F5", RED, RED, red={1, 2})
arrow("M692 310 H702 V336 H964 V470 H996", GRN)
t(974, 402, "managed identity, no keys", 9.5, 700, GRN, "middle", -90)
arrow("M964 470 V566 H996", RED, True)
t(974, 520, "denied (403)", 9.5, 700, RED, "middle", -90)

# clients (left)
card(30, 150, 240, 96, "Browser (students, technicians)", ["https://<DNS name>", "session cookie, HTTPS only"], "#EEF2FF", "#4F46E5", "#3730A3")
card(30, 270, 240, 96, "Photo download via SAS", ["browser → blob URL + SAS", "read-only, 5 min, HTTPS only", "signed with a user-delegation key"], "#ECFDF5", GRN, "#065F46")
card(30, 390, 240, 100, "Admin laptop (Azure CLI)", ["az login (Entra ID, MFA)", "scripts/azure/01-07, 99", "SSH key, NSG: admin /32 only"], "#FFFFFF", MUT, INK, "6 4")
card(30, 520, 240, 104, "Blocked from the internet", ["5432 PostgreSQL", "8000 app · 8001 MCP", "no NSG rule + bound to 127.0.0.1"], "#FFF5F5", RED, RED, red={0, 1, 2})

arrow("M270 198 H330 V274 H356")
t(300, 190, "HTTPS 443", 10, 700, INK, "middle")
arrow("M270 318 H285 V680 H1310 V600 H1270", GRN, True)
t(780, 674, "SAS link goes straight to Blob Storage, not through the VM", 10, 700, GRN, "middle")
arrow("M270 440 H342", MUT, True)
t(306, 432, "SSH 22", 10, 400, MUT, "middle")
arrow("M270 572 H300", RED, True)

# badges
badge(340, 156, "Z1"); badge(1004, 442, "Z2"); badge(30, 282, "Z3"); badge(512, 232, "Z4")

# legend
t(30, 716, "Where access is checked", 13, 700, INK)
badge(40, 738, "Z1"); t(60, 742, "NSG at the subnet: only 443/80 from the internet and 22 from the admin /32; everything else hits DenyAllInBound (5432, 8000, 8001 time out)", 11)
badge(40, 762, "Z2"); t(60, 766, "Azure RBAC on the data plane: the VM's managed identity has Storage Blob Data Contributor on the photos container only (+ Delegator to sign SAS)", 11)
badge(40, 786, "Z3"); t(60, 790, "SAS: read-only, expires after 5 min, HTTPS only; edited permissions or an expired link → 403; no SAS → 409 (public access disabled)", 11)
badge(40, 810, "Z4"); t(60, 814, "App: sessions, roles and per-user ownership exactly as on AWS (same code); API tokens for the MCP server", 11)

svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H + 14}" width="{W}" height="{H + 14}" font-family="Inter, Segoe UI, Arial, sans-serif">'
       '<defs>'
       + "".join(f'<marker id="{i}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="{c}"/></marker>'
                 for i, c in [("a", INK), ("ab", MUT), ("ar", RED), ("ag", GRN)])
       + '</defs>'
       f'<rect width="{W}" height="{H + 14}" fill="#FFFFFF"/>' + "".join(o) + "</svg>")
out = Path(__file__).resolve().parents[2] / "docs" / "diagrams" / "azure-architecture.svg"
out.write_text(svg, encoding="utf-8")
print("wrote", out)
