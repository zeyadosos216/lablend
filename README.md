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
| 9 | Bonus: MCP server (Streamable HTTP, bearer auth, 9 tools) | ✅ Done |
| 10 | Bonus: in-app AI assistant (tool loop over MCP) | ✅ Live on the Gemini API free tier ([run](docs/evidence/agent-live-run.md)) |
| 10b | Bonus: Claude / Codex runs and demo video | 🟡 Claude + Codex runs done ([Claude](docs/evidence/claude-connector-run.md), [Codex](docs/evidence/codex-run.md)); video to record |
| 12 | Bonus: the same stack on Azure (VNet, NSG, VM, managed disk, Blob, RBAC) | ✅ Done ([report](docs/LabLend_Azure_Bonus_Report.pdf)); video to record |
| 11 | Testing, report, diagrams, demo plan | ✅ Done |

## Architecture

- **Network:**
  - Custom VPC with a public subnet (EC2) and a private subnet (no route to the internet, no NAT).
  - Security group allows 80/443 from anywhere and 22 only from the admin IP.
- **Compute:** one EC2 t3.small (Amazon Linux 2023, IMDSv2) running a Docker Compose stack.
- **Containers:**
  - `caddy` (HTTPS, the only service with public ports) → `app` (FastAPI) → `db` (PostgreSQL 16, no published port).
  - `backup` (pg_dump to S3 after every start and every 24 h).
  - `mcp` (MCP server for AI clients): reachable only through Caddy at `/mcp`; it calls the app's API, never the database.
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
compose.azure.yaml   Azure VM overrides: data on the managed data disk (/data), photos in Blob Storage
scripts/aws/         numbered AWS CLI scripts (see below)
scripts/azure/       numbered Azure CLI scripts for the Azure bonus (see below)
scripts/server/dc    on the server: docker compose with the right files
tests/smoke_test.py  31 end-to-end checks against any base URL
tests/mcp_test.py    22 MCP checks: auth, discovery, read/write tools, isolation, validation
tests/agent_offline_test.py  agent loop test with a scripted model (no API cost)
docs/evidence/       measured results (each file names the script that made it)
docs/                proposal, cost estimate, contribution log, AI declaration
mcp_server/          MCP server (FastMCP, Streamable HTTP) + Dockerfile
app/lablend/agent.py in-app AI assistant: Claude tool-calling loop over the MCP server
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
| `15-inspect-labrole.sh` | `aws-labrole.md`: LabRole, instance profile and attached policies (read-only IAM calls) |
| `08-ebs-persistence.sh` | `aws-ebs-persistence.md`: container recreation, stop/start, snapshot restore |
| `10-inspect-https.sh` | `aws-https.md` |
| `11-backup-restore.sh` | `aws-backup.md`: S3 backup restored into a scratch database |
| `12-inspect-ops.sh` | `aws-operations.md`: metrics, logs, two failure scenarios |
| `14-inspect-mcp.sh` | `mcp-server.md`: MCP endpoint, 401 checks, tool list, MCP and agent tests, tool-call log |
| `98-teardown-test.sh` | `aws-cleanup-test.md`: real teardown of a throw-away copy |
| `python scripts/check-prices.py` | `aws-prices.md`: unit prices checked against the public AWS Price List (no AWS credentials needed) |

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

## Submission package

```powershell
.\scripts\make-submission.ps1
```

Builds `..\Submission\` (both reports as PDF and Word, the committed source code without secrets, a `Videos` folder and a `README.txt`) and zips it as `..\CSE363_LabLend_Final_Submission.zip`. Put the videos in `Submission\Videos` and run it again to include them.

## Useful commands

```bash
docker compose logs -f app          # follow application logs (on EC2: dc logs -f app)
docker compose ps                   # status and health
docker compose restart app          # restart one service
docker compose down                 # stop (data is kept)
docker compose down -v              # stop AND delete local data (local only)
```

## Azure deployment (bonus)

The same Compose stack runs on an Azure VM, with Azure equivalents for each AWS service. The full write-up is in [`docs/LabLend_Azure_Bonus_Report.pdf`](docs/LabLend_Azure_Bonus_Report.pdf), and the diagram is [`docs/diagrams/azure-architecture.png`](docs/diagrams/azure-architecture.png).

| AWS | Azure |
|---|---|
| VPC, subnets, security group | VNet `lablend-vnet` with a public and a private subnet, each with its own NSG |
| EC2 t3.small + EBS data volume | VM `lablend-vm` (Ubuntu 24.04, Standard_B2s) + managed data disk `lablend-data` at `/data` |
| LabRole instance profile | system-assigned managed identity with least-privilege RBAC roles |
| S3 bucket, versioning, presigned URLs | storage account with blob versioning and soft delete, user-delegation SAS links; shared keys disabled |
| EBS snapshot | incremental managed-disk snapshot, restored to a new disk |

Run the scripts in Git Bash with the Azure CLI after `az login`. Shared settings (region, names) are in `scripts/azure/config.sh`. The Azure for Students policy only allows a few EU regions, so the default region is `denmarkeast`.

| Step | Script | What it does |
|---|---|---|
| 1 | `01-network.sh` | resource group, VNet, public/private subnets, NSGs (443/80 from the internet, 22 from your IP only) |
| 2 | `02-storage.sh` | storage account (HTTPS only, TLS 1.2+, no public or shared-key access), containers `photos` and `admin-only`, versioning + soft delete |
| 3 | `03-vm.sh` | the VM with a static public IP and DNS name, managed identity, separate data disk; cloud-init installs Docker |
| 4 | `04-rbac.sh` | role assignments: Blob Data Contributor on the `photos` container only, Blob Delegator for SAS signing |
| 5 | `05-deploy.sh` | copies the committed code, creates the VM `.env` (`STORAGE_BACKEND=azure`), starts the stack with Caddy HTTPS |
| 6 | `06-snapshot-restore.sh` | persistence and recovery tests → `docs/azure/evidence/disk-snapshot-restore.md` |
| 7 | `07-inspect.sh` | network, RBAC allowed/denied and storage checks → `docs/azure/evidence/azure-checks.md` |
| — | `99-teardown.sh` | deletes the whole resource group `lablend-rg` (cannot be undone) |

On the VM, `scripts/server/dc` picks `compose.azure.yaml` because `STORAGE_BACKEND=azure`. Azure portal screenshots are in [`docs/azure/screenshots/`](docs/azure/screenshots/), and the smoke test against the Azure deployment is in [`docs/azure/evidence/smoke-test.md`](docs/azure/evidence/smoke-test.md).

## MCP server and AI assistant (bonus)

```mermaid
flowchart LR
  subgraph Clients
    C[Claude<br>custom connector]
    X[Codex<br>MCP client]
    U[Browser:<br>Assistant page]
  end
  subgraph EC2["EC2 (security group: 80/443 public, 22 admin IP only)"]
    K[Caddy :443<br>TLS, Let's Encrypt]
    A[app :8000<br>FastAPI + agent loop]
    M[mcp :8001<br>FastMCP]
    D[(PostgreSQL<br>no published port)]
  end
  L[Claude API<br>claude-opus-5-5]
  C -- "HTTPS /mcp + Bearer token" --> K
  X -- "HTTPS /mcp + Bearer token" --> K
  U -- "HTTPS, session cookie" --> K
  K -- "/mcp" --> M
  K -- "everything else" --> A
  A -- "tool loop" --> L
  A -- "MCP over internal network + user's token" --> M
  M -- "REST /api/v1 with the caller's token" --> A
  A --> D
```

Authentication happens in two places:
- **The MCP server** rejects any request without a valid LabLend token (HTTP 401) before handling MCP messages.
- **The app's API** applies the token's user, scope (read/write) and ownership rules to every tool call.

One token therefore only ever reaches its own user's data.

**MCP URL:** `https://lablend.duckdns.org/mcp` (Streamable HTTP, port 443). Locally: `http://127.0.0.1:8001/mcp`.

### Tools

| Tool | Access | Inputs (`?` = optional) | Purpose |
|---|---|---|---|
| `whoami` | read | none | which user, role and scope this connection acts for |
| `search_equipment` | read | `query?` string ≤100, `category?` string ≤50 | search by text and/or category |
| `check_availability` | read | `equipment_id` int >0, `start`, `end` (ISO 8601, e.g. `2026-12-07T10:00`) | is one item free for a slot; conflicting windows if not |
| `find_free_equipment` | read | `start`, `end`, `query?` string ≤100 | everything free for a slot |
| `list_my_bookings` | read | none | the caller's own bookings and waitlist entries |
| `get_equipment_history` | read | `equipment_id` int >0 | condition-photo history of an item |
| `create_booking` | **write** | `equipment_id` int >0, `start`, `end`, `purpose?` string ≤200 | book (max 8 h; high-value items wait for technician approval) |
| `cancel_booking` | **write** | `booking_id` int >0 | cancel one of the caller's own bookings |
| `join_waitlist` | **write** | `equipment_id` int >0, `start`, `end` | queue for a taken slot |

Each tool has a description and a typed input schema with limits; the full generated table (descriptions as the server sends them) is in [`docs/evidence/mcp-server.md`](docs/evidence/mcp-server.md). Inputs are validated again on the server: date format, end after start, positive ids, lengths, ownership. Each call is logged with the tool name, a token fingerprint, the status and the duration. Tokens themselves are never logged.

### Bonus configuration

| Variable | Where | Default | Meaning |
|---|---|---|---|
| `DOMAIN` | `.env` (EC2) | empty | public host name; the MCP server only accepts requests for this host (DNS-rebinding protection) |
| `MCP_PORT` | `.env` | `8001` | MCP container port, published on `127.0.0.1` only; the internet reaches `/mcp` through Caddy on 443 |
| `LABLEND_API_URL` | compose (`mcp` service) | `http://app:8000` | the app API the MCP server calls; it never connects to the database |
| `MCP_URL` | compose (`app` service) | `http://mcp:8001/mcp` | where the in-app agent discovers and calls tools (inside the Compose network) |
| `AGENT_PROVIDER`, `AGENT_BASE_URL`, `AGENT_API_KEY`, `ANTHROPIC_API_KEY`, `AGENT_MODEL`, `AGENT_EFFORT` | `.env` | see "In-app assistant" | the model behind the in-app agent (deployed: Gemini free tier) |

Bonus-only architecture diagram (clients, agent, MCP server, EC2 / security group / proxy, where authentication happens): [`docs/diagrams/bonus-architecture.png`](docs/diagrams/bonus-architecture.png). Rubric self-check and live-run log: [`docs/bonus.md`](docs/bonus.md).

### Create a token

Sign in and open **API tokens** in the site menu. Create a **Read only** token for demos, or **Read and write** to allow booking. The token is shown once; only its hash is stored, and it can be revoked at any time.

### Claude (custom connector)

1. In Claude, open the connector settings and choose to add a **custom connector**.
2. Name `LabLend`; URL `https://lablend.duckdns.org/mcp`.
3. Under authentication, add the request header `Authorization` with the value `Bearer <your token>` (no OAuth).
4. Enable the connector in a chat and ask, for example: *"Which oscilloscopes are free tomorrow 10–12?"*

### Codex

Put the token only in an environment variable, never in the config file or the repository:

```bash
export LABLEND_MCP_TOKEN="<your token>"
```

`~/.codex/config.toml`:

```toml
[mcp_servers.lablend]
url = "https://lablend.duckdns.org/mcp"
bearer_token_env_var = "LABLEND_MCP_TOKEN"
```

Start Codex, run `/mcp` to see the server and its 9 tools, then ask it to use one.

### In-app assistant

The **Assistant** page runs a tool-calling loop (`app/lablend/agent.py`) on one of two model providers: **Claude** (Anthropic API) or any **OpenAI-compatible** API. The deployed demo uses the **Gemini API free tier** (`gemini-3.5-flash-lite`); the bonus guide allows any LLM provider, including free tiers.
- **Tools are discovered at runtime.** On every message the agent connects to the MCP server, lists its tools and passes them to the model; no tool is hard-coded.
- **The loop:** the model chooses a tool, the agent calls it on the MCP server and returns the result, until the answer is ready (at most 8 model calls per message).
- **Every tool call is shown on the page** with its arguments, status and timing.
- **Token:** the agent uses a write token named *In-app assistant*, created for the signed-in user and revoked on *New chat* or after 30 minutes idle.
- **Untrusted data:** the system prompt treats tool results as data and never follows instructions found inside them.

| Variable (`.env`) | Default | Meaning |
|---|---|---|
| `AGENT_PROVIDER` | `anthropic` | `anthropic` (Claude) or `openai` (any OpenAI-compatible Chat Completions API) |
| `ANTHROPIC_API_KEY` | empty | Claude API key (provider `anthropic`); empty switches the assistant off |
| `AGENT_BASE_URL` | empty | provider `openai`: e.g. `https://generativelanguage.googleapis.com/v1beta/openai` (Gemini) or `https://api.groq.com/openai/v1` (Groq) |
| `AGENT_API_KEY` | empty | provider `openai`: the provider's API key |
| `AGENT_MODEL` | `claude-opus-5-5` | model used by the loop (deployed: `gemini-3.5-flash-lite`) |
| `AGENT_EFFORT` | `medium` | Claude only: `low` / `medium` / `high` reasoning effort (cost vs. quality) |

To set the key on EC2 without it ever being shown or typed on a command line:
1. Copy a key: Gemini (free) from aistudio.google.com/apikey, Groq (free) from console.groq.com/keys, or Claude from platform.claude.com → API keys.
2. Run `bash scripts/aws/13-agent-key.sh`. It recognises the provider from the key, reads it from the clipboard, writes the server `.env` over SSH, clears the clipboard and restarts the app. `AGENT_MODEL=<name>` picks another model.

On 2026-12-19 the free Gemini models differed a lot in speed: `gemini-3.5-flash` timed out (60–90 s) and `gemini-3.8-flash` returned 503 (high demand), while `gemini-3.5-flash-lite` answered tool calls in under 1 s, so the demo uses Flash-Lite. Live run: [`docs/evidence/agent-live-run.md`](docs/evidence/agent-live-run.md).

### Testing

```bash
DEMO_PASSWORD=<value> python tests/mcp_test.py https://lablend.duckdns.org https://lablend.duckdns.org/mcp
docker compose exec -T app python - < tests/agent_offline_test.py   # agent loop, scripted model, no API cost
```

### Troubleshooting (MCP)

| Symptom | Cause / fix |
|---|---|
| 401 `Invalid or revoked token` | the token was revoked, mistyped, or lacks the `Bearer ` prefix |
| Tool error `Not allowed: This token is read-only` | use a read-and-write token for booking tools |
| 421 / `Invalid Host header` | the MCP server only accepts its own domain; `DOMAIN` in the server `.env` must match the URL |
| Connector offline | the lab session ended (the instance is stopped); start it with `03-ec2.sh` |
| Assistant page says "not set up" | set a model key with `13-agent-key.sh` |
| Assistant says "Could not reach the language model" | the free model is overloaded or slow: switch `AGENT_MODEL` (e.g. a *-lite* model) in the server `.env` and run `dc up -d app` |
| Assistant says "busy (rate limit)" | free-tier per-minute limit; wait a minute |

## Project documents

| Document | Contents |
|---|---|
| [`docs/LabLend_Final_Report.pdf`](docs/LabLend_Final_Report.pdf) (`.docx` next to it) | final technical report (Milestone C) |
| [`docs/diagrams/architecture-v2.png`](docs/diagrams/architecture-v2.png) | architecture as deployed, with data flows and authentication points |
| [`docs/LabLend_Azure_Bonus_Report.pdf`](docs/LabLend_Azure_Bonus_Report.pdf) (`.docx` next to it) | Azure bonus report: architecture, service mapping, security, persistence and recovery tests, AWS comparison |
| [`docs/test-cases.md`](docs/test-cases.md) | T1–T8 and E1–E12: goal, steps, expected, actual, result, evidence |
| [`docs/research.md`](docs/research.md) | engineering decisions, alternatives, measurements and sources |
| [`docs/cost-estimate.md`](docs/cost-estimate.md) | monthly cost, assumptions, hidden charges, cleanup |
| [`docs/demo-script.md`](docs/demo-script.md) | 15-minute live demo plan, bonus video script, likely oral questions |
| [`docs/contribution-log.md`](docs/contribution-log.md) · [`docs/ai-assistance.md`](docs/ai-assistance.md) | individual contributions; AI-assistance declaration |
| [`docs/evidence/`](docs/evidence/) | measured outputs of every test script |
