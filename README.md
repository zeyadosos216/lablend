# LabLend — Lab Equipment Booking on AWS

LabLend lets university students find and book lab equipment (oscilloscopes, Arduino kits, multimeters, …) by time slot, and return it with a condition photo. Lab technicians manage the inventory, approve bookings for high-value items, and track damage history and overdue returns.

> CSE363 Cloud Computing Project — Alamein International University
> Live (during lab sessions): **https://lablend.duckdns.org**

## Status

| Phase | Description | Status |
|---|---|---|
| 0 | Tooling and repository setup | ✅ Done |
| 1 | Proposal (Milestone A) | ✅ Draft ready |
| 2 | Application (local, Docker Compose) | ✅ Done |
| 3 | Docker hardening + measurements | ✅ Done |
| 3b | UI: responsive design, animations, accessibility | ✅ Done |
| 4 | AWS network: VPC, subnets, IGW, routes, security group | ✅ Done |
| 5 | AWS: EC2 host + EBS data volume, app live on EC2 | ✅ Done |
| 6 | AWS: S3 storage, IAM tests, EBS persistence tests | ✅ Done |
| 7 | HTTPS: Elastic IP, DuckDNS, Caddy + Let's Encrypt | ✅ Done |
| 8 | Operations: backups, failure recovery, cost, cleanup | ✅ Done |
| 9–10 | Bonus: MCP server + AI agent | ⬜ |
| 11 | Testing, report, final package | ⬜ |

## Architecture

- **Network:**
  - Custom VPC with a public subnet (EC2) and a private subnet (no route to the internet, no NAT).
  - Security group allows 80/443 from anywhere and 22 only from the admin IP.
- **Compute:** one EC2 t3.small (Amazon Linux 2023, IMDSv2) running a Docker Compose stack.
- **Containers:**
  - `caddy` (HTTPS, the only service with public ports) → `app` (FastAPI) → `db` (PostgreSQL 16, no published port).
  - `backup` (pg_dump to S3 after every start and every 24 h).
  - `mcp` (MCP server) comes in Phase 9.
- **Storage:**
  - Database files, uploads and certificates live on a separate **EBS** volume at `/data`.
  - Condition photos, usage reports and database backups go to a private, versioned, encrypted **S3** bucket (Block Public Access on, HTTPS-only policy), shared through short-lived presigned URLs.
- **Identity:** the EC2 instance profile (LabRole). There are no access keys on the server or in the repository.

## Features

- **Find & book** equipment by time slot. High-value items need technician approval, and a PostgreSQL exclusion constraint blocks double bookings.
- **Return with a condition photo.** Photos of the same item are versions of one S3 object, which gives a full condition history.
- **Waitlist** for busy slots, **overdue** detection, and a **QR label** per item.
- **Technician dashboard:** approvals, overdue returns, equipment status, and a CSV usage report shared via a short-lived link.
- **JSON API** (`/api/v1`, docs at `/docs`) with personal **read-only or write API tokens**.

## Repository layout

```
app/                 FastAPI application, Dockerfile (multi-stage, non-root)
backup/              backup sidecar image (pg_dump + AWS CLI)
caddy/Caddyfile      reverse proxy: TLS, redirect, security headers
compose.yaml         base stack (app + db), used locally and on EC2
compose.ec2.yaml     EC2 overrides: data on EBS (/data), backup sidecar
compose.https.yaml   EC2 overrides: Caddy in front, app on loopback only
scripts/aws/         numbered AWS CLI scripts (see below)
scripts/server/dc    on the server: docker compose with the right files
tests/smoke_test.py  31 end-to-end checks against any base URL
docs/evidence/       measured results (each file names the script that made it)
docs/                proposal, cost estimate, contribution log, AI declaration
mcp_server/          MCP server (Phase 9)
```

## Local startup

Prerequisites: Docker Desktop (Engine + Compose v2), Git, Python 3 (for the tests).

```bash
git clone https://github.com/zeyadosos216/lablend.git
cd lablend
cp .env.example .env          # then replace every "change-me" value
docker compose up -d --build
docker compose ps             # both services should show "(healthy)"
```

Open http://localhost:8000. With `SEED_DEMO_DATA=true`, these synthetic accounts exist (the password is `DEMO_PASSWORD` from `.env`):

| Account | Role |
|---|---|
| nour@lablend.test | student |
| omar@lablend.test | student |
| tech@lablend.test | technician |

Locally, photos and reports are stored in a Docker volume (`STORAGE_BACKEND=local`); on AWS they go to S3.

## AWS deployment (Learner Lab, us-east-1)

Run the scripts in **Git Bash** (Windows), or any bash with AWS CLI v2:
- Each script is idempotent and safe to re-run; resources are found by their `Name`/`Project` tags.
- No credentials are stored. Paste the Learner Lab *AWS Details → AWS CLI* block into `~/.aws/credentials`.
- The SSH key is the lab's `vockey`, saved as `~/.ssh/labsuser.pem`.

| Step | Script | What it does |
|---|---|---|
| 1 | `01-network.sh` | VPC, public/private subnets, internet gateway, route tables, security group (SSH from your IP only) |
| 2 | `03-ec2.sh` | launches (or starts) the t3.small with LabInstanceProfile, IMDSv2, and a separate 10 GiB gp3 data volume |
| 3 | `04-deploy.sh` | copies the committed code, creates the server `.env` with random secrets (on the server only), builds and starts the stack, checks `/health` from the internet |
| 4 | `06-s3.sh` | private versioned bucket + lifecycle rules; switches the app to S3 storage |
| 5 | `09-https.sh` then `09-https.sh <name>.duckdns.org` | Elastic IP, then HTTPS with Caddy once the DuckDNS name points at it |

**Each new lab session:**
1. Start the lab and refresh `~/.aws/credentials`.
2. Run `bash scripts/aws/03-ec2.sh`. The stack restarts by itself.
3. To ship new code, commit, then run `04-deploy.sh`.

**Evidence scripts** (write `docs/evidence/*.md`; personal data is masked):

| Script | Evidence |
|---|---|
| `02-inspect-network.sh` | `aws-network.md` |
| `05-inspect-ec2.sh` | `aws-ec2.md` |
| `07-inspect-s3-iam.sh` | `aws-s3-iam.md`: access tests, IAM AccessDenied |
| `08-ebs-persistence.sh` | `aws-ebs-persistence.md`: container recreation, stop/start, snapshot restore |
| `10-inspect-https.sh` | `aws-https.md` |
| `11-backup-restore.sh` | `aws-backup.md`: S3 backup restored into a scratch database |
| `12-inspect-ops.sh` | `aws-operations.md`: metrics, logs, two failure scenarios |
| `98-teardown-test.sh` | `aws-cleanup-test.md`: real teardown of a throw-away copy |

## Testing

```bash
DEMO_PASSWORD=<value> python tests/smoke_test.py http://localhost:8000
DEMO_PASSWORD=<value> python tests/smoke_test.py https://lablend.duckdns.org
```

The smoke test runs 31 end-to-end checks: both workflows, access-control rules, photo versions, presigned links, report export, and page rendering. On EC2, `DEMO_PASSWORD` is in the server's `~/lablend/.env`.

Docker evidence (Windows PowerShell, stack running locally):

```powershell
.\scripts\docker-checks.ps1     # health, app->db allowed, host->db blocked, non-root, crash recovery
.\scripts\measure-docker.ps1    # naive vs optimized image: size, build and rebuild time
```

UI screenshots (headless Microsoft Edge or Chrome, Node 22+): `node scripts/ui-screenshots.mjs`, which saves to `docs/screenshots/`.

## Troubleshooting

| Symptom | Diagnose | Fix |
|---|---|---|
| Site down, `/health` returns 503 `database unreachable` | `dc ps` (db not running), `dc logs app` | `dc start db`; the app reconnects by itself |
| Site returns 502 | Caddy is up, the app is not: `dc ps`, `dc logs app` | the restart policy normally recovers in seconds; else `dc up -d app` |
| `ssh` times out | your public IP changed, so the SSH rule no longer matches | re-run `01-network.sh` (updates the rule) |
| AWS CLI `ExpiredToken` | lab credentials last about 4 h | paste the new AWS CLI block from the lab page |
| HTTPS certificate not issued | the DuckDNS name must resolve to the Elastic IP: `nslookup <name> 8.8.8.8` | fix the IP on duckdns.org, then `dc restart caddy` |
| App cannot reach S3 from the container | the IMDSv2 hop limit must be 2 for containers | `06-s3.sh` sets it; check `aws ec2 describe-instances … MetadataOptions` |

`dc` means `~/lablend/scripts/server/dc` on the server: `docker compose` with the right compose files.

## Operations and cost

- **Backups:**
  - The `backup` sidecar uploads a verified `pg_dump` to `s3://…/backups/` (kept 14 days).
  - EBS snapshots cover the whole data volume.
  - Both restore paths were tested.
- **Monitoring:** EC2 status checks and CloudWatch basic metrics (CPU, network, status-check failures), container health checks, and `dc logs`. Caddy writes JSON access logs.
- **Cost:** about **$6/month** in the lab usage pattern, or about **$20/month** if always on. Details, assumptions and hidden charges are in [`docs/cost-estimate.md`](docs/cost-estimate.md).

## Teardown

```bash
bash scripts/aws/99-teardown.sh                 # dry run: lists everything that would be deleted
bash scripts/aws/99-teardown.sh --yes           # delete everything (instance, Elastic IP, volume,
                                                #   snapshots, bucket with all versions, network)
bash scripts/aws/99-teardown.sh --yes --keep-data   # keep the data volume, snapshots and bucket
```

It only touches resources tagged `Project=lablend` and checks afterwards that nothing is left. After teardown, release the DuckDNS name and check the remaining credit on the Learner Lab page.

## Useful commands

```bash
docker compose logs -f app          # follow application logs (on EC2: dc logs -f app)
docker compose ps                   # status and health
docker compose restart app          # restart one service
docker compose down                 # stop (data is kept)
docker compose down -v              # stop AND delete local data (local only)
```

## Still to come

MCP server and AI agent (bonus), final report.
