# LabLend — Lab Equipment Booking on AWS

LabLend lets university students find and book lab equipment (oscilloscopes, Arduino kits, multimeters, …) by time slot, and return it with a condition photo. Lab technicians manage the inventory, approve bookings for high-value items, and track damage history and overdue returns.

> CSE363 Cloud Computing Project — Alamein International University

## Status

| Phase | Description | Status |
|---|---|---|
| 0 | Tooling and repository setup | ✅ Done |
| 1 | Proposal (Milestone A) | ✅ Draft ready |
| 2 | Application (local, Docker Compose) | ✅ Done |
| 3 | Docker hardening + measurements | ✅ Done |
| 3b | UI polish: responsive design, animations, accessibility | ✅ Done |
| 4 | AWS network: VPC, subnets, IGW, routes, security group | ✅ Done |
| 5 | AWS: EC2 host + EBS data volume, app live on EC2 | ✅ Done |
| 6 | AWS: S3 storage, IAM tests, EBS persistence tests | ⬜ |
| 7 | HTTPS reverse proxy | ⬜ |
| 8 | Operations, backup/restore, cost | ⬜ |
| 9–10 | Bonus: MCP server + AI agent | ⬜ |
| 11 | Testing, report, final package | ⬜ |

## Planned architecture

- **Compute:** one Amazon EC2 instance (Amazon Linux 2023) in the public subnet of a custom VPC, running a Docker Compose stack.
- **Containers:** `caddy` (HTTPS reverse proxy) → `app` (FastAPI) → `db` (PostgreSQL, port not published), plus `mcp` (MCP server) and `backup` (nightly database dump to S3).
- **Storage:** database files and uploads on a separate **EBS** volume; condition photos and exported reports in a versioned **S3** bucket with Block Public Access enabled, shared via presigned URLs.
- **Identity:** EC2 instance profile (LabRole) — no access keys on the server or in the repository.

## Repository layout

```
app/            FastAPI application (API, UI, AI agent)
mcp_server/     MCP server (Streamable HTTP, bearer-token auth)
infra/          AWS CLI scripts: network, EC2 bootstrap, teardown
scripts/        Operational scripts: status, backup, restore checks
tests/          Automated tests
docs/           Proposal, report, diagrams, decision records
docs/evidence/  Screenshots and command outputs used as evidence
```

## Features

- **Find & book** equipment by time slot; high-value items need technician approval; double bookings are blocked by a PostgreSQL exclusion constraint.
- **Return with a condition photo**; photos of the same item are versions of one storage object, giving a full condition history.
- **Waitlist** for busy slots, **overdue** detection, **QR labels** per item.
- **Technician dashboard**: approvals, overdue returns, equipment status, CSV usage report shared via a short-lived link.
- **JSON API** (`/api/v1`, docs at `/docs`) with personal **read-only or write API tokens**.

## Prerequisites

- Docker Desktop (Docker Engine + Compose v2)
- Git
- AWS CLI v2 (for the AWS deployment phases)

## Local startup

```bash
git clone https://github.com/zeyadosos216/lablend.git
cd lablend
cp .env.example .env          # then replace every "change-me" value
docker compose up -d --build
docker compose ps             # both services should show "(healthy)"
```

Open http://localhost:8000. With `SEED_DEMO_DATA=true`, these synthetic accounts exist (password = `DEMO_PASSWORD` from `.env`):

| Account | Role |
|---|---|
| nour@lablend.test | student |
| omar@lablend.test | student |
| tech@lablend.test | technician |

Locally, photos and reports are stored in a Docker volume (`STORAGE_BACKEND=local`); on AWS they go to S3.

## Testing

```bash
DEMO_PASSWORD=<value from .env> python tests/smoke_test.py http://localhost:8000
```

Runs 28 end-to-end checks covering both workflows and the access-control rules.

Docker evidence (Windows PowerShell, stack running):

```powershell
.\scripts\docker-checks.ps1     # health, app->db allowed, host->db blocked, non-root, crash recovery
.\scripts\measure-docker.ps1    # naive vs optimized image: size, build and rebuild time
```

Results are saved in `docs/evidence/`.

UI screenshots (headless Microsoft Edge or Chrome, Node 22+, saved to `docs/screenshots/`):

```powershell
$env:DEMO_PASSWORD = "<value from .env>"
node scripts/ui-screenshots.mjs
```

The interface uses plain CSS and a small script (`static/app.js`): page transitions, staggered entrances, toasts, loading buttons, count-up statistics and a photo drop zone with preview. Every page still works without JavaScript, and all motion is switched off for users who enable *reduce motion* in their operating system. Latest measurement: the optimized image is **81% smaller** (351 MB vs 1808 MB) and rebuilds after a code change in **2.2 s vs 34.6 s**.

## Useful commands

```bash
docker compose logs -f app          # follow application logs
docker compose ps                   # status and health
docker compose restart app          # restart one service
docker compose down                 # stop (data volumes are kept)
docker compose down -v              # stop AND delete local data
```

## Sections to be completed

AWS deployment · Troubleshooting · Teardown · MCP server and connectors
