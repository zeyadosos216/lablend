# LabLend: demonstration scripts

Three scripts: the **live team demonstration** (12–15 min, brief §9), the **bonus demo video** (bonus guide §6) and the **Azure bonus video** (5–8 min). Presenters follow the lead areas in the proposal (7 members); every member must present a part and be ready for questions on any part.

## 0. Before the demonstration (about 20 minutes ahead)

| # | Step | Command / where | Check |
|---|---|---|---|
| 1 | Start the Learner Lab; paste the **AWS CLI** block into `~/.aws/credentials` | Learner Lab page → AWS Details | `aws sts get-caller-identity` works |
| 2 | Start the server (if stopped) | `bash scripts/aws/03-ec2.sh` | instance running, Elastic IP attached |
| 3 | If your public IP changed, update the SSH rule | `bash scripts/aws/01-network.sh` | `ssh` works |
| 4 | Confirm the stack is healthy | `ssh … '~/lablend/scripts/server/dc ps'` | 5 services `(healthy)` |
| 5 | Run the smoke test once | `python tests/smoke_test.py https://lablend.duckdns.org` | 31/31 |
| 6 | Open browser tabs | site (signed out), AWS console (EC2, S3, VPC), terminal in the repo, `docs/diagrams/architecture-v2.png` | all ready |
| 7 | Prepare tokens (bonus) | site → API tokens: one **read** token for the demo | copied to a password manager, **never on screen** |
| 8 | Hide secrets | close `.env` files and the credentials file; turn off notifications | — |

Presigned URLs signed with lab credentials stop working when the session ends, so create them during the demo, not before (brief §12).

## 1. Live demonstration: 15 minutes

| Time | Part (brief §9) | Presenter | What to show | What to say (key points) |
|---|---|---|---|---|
| 0:00–2:00 | **1. Problem and architecture** | Rahma Hamdy | `architecture-v2.png` | Students lose time finding free equipment; technicians cannot track condition. Two workflows: book, return with a photo. One EC2 instance in a custom VPC; Caddy → app → PostgreSQL in Compose; data on EBS, files on S3; LabRole instead of keys. Point at A1–A4: where authentication happens. |
| 2:00–5:00 | **2. Live user workflow** | Ahmed Sherif | site in the browser | Student: search "oscilloscope" → open an item → check a slot → book. A high-value item shows **pending**. Technician (second window): approve. Student: return with a photo; the item's condition history shows the new version. Try to double-book the same slot → refused (database constraint). |
| 5:00–8:00 | **3. AWS deployment and security** | Zeyad Osama (network) + Haneen Ehab (IAM) | AWS console + terminal | VPC with public and private subnets, route tables, security group (80/443 any, 22 admin /32). From the laptop: `curl https://lablend.duckdns.org/health` works; `bash -c 'echo > /dev/tcp/54.225.66.187/5432'` and `:8000` fail = **2 blocked paths**. IAM: instance profile LabRole; `iam:CreateUser` is denied (`aws-s3-iam.md`). HTTP redirects to HTTPS. |
| 8:00–11:30 | **4. Docker and storage** | Ahmed Wael (Docker) + Ahmed Mohamed (EBS/S3) | terminal (ssh) + S3 console | `dc ps`, `dc logs --tail 5 app`, health checks. **Failure live:** `dc stop db` → site shows 503 → diagnose with `dc ps` → `dc start db` → back. S3: object versions of `equipment/<id>/condition`; open a presigned link → works; explain it expires in 5 min; anonymous URL → 403. EBS: separate `/data` volume; show the snapshot and the restore result (`aws-ebs-persistence.md`). |
| 11:30–14:00 | **5. Validation, research, limitations** | Fatema Fathy | `test-cases.md`, `research.md`, `cost-estimate.md` | 20/20 tests with evidence files. Measured: image 1924 → 453 MB, rebuild 81.3 → 2.4 s. Decisions: Caddy vs load balancer ($0 vs ~$16/month), EBS vs S3 per data type, Elastic IP trade-off. Cost ≈ $6/month in the lab pattern; the Elastic IP is the largest item. Limitations: single instance (no HA), RPO up to 24 h for dumps. Cleanup: `99-teardown.sh`, tested on a throw-away copy. |
| 14:00–15:00 | Bonus (if time) | whole team | Assistant page | Ask "Book an Arduino kit tomorrow 10–12"; point at the tool-call chips (search → check → book). |

**If something fails live:** say what you see, diagnose with `dc ps` / `dc logs`, and recover. A recovered failure demonstrates R8 well. Backup plan: the evidence files and screenshots in `docs/`.

## 2. Bonus demo video: 5–7 minutes

Record the screen at 1080p. Tokens must never be visible. Paste them from a password manager into fields that mask them, or blur them in editing.

The presenter split is a proposal; change it if the team prefers another one.

| # | Segment (bonus guide §6) | Proposed presenter | Steps | Must be visible |
|---|---|---|---|---|
| 0 | **Intro** (≈ 20 s) | Rahma Hamdy | Show `docs/diagrams/bonus-architecture.png` | clients → MCP server → app API; where the token is checked |
| 1 | **App's agent, multi-step task** (≈ 2 min) | Ahmed Sherif | Sign in as a student → **Assistant** → *"Is an Arduino kit free tomorrow 14:00–16:00? If so, book it for my embedded systems lab."* → open each tool chip | chips `search_equipment` → `check_availability` → `create_booking` with arguments and status; then *My bookings* shows the booking |
| 2 | **Claude with the custom connector** (≈ 1.5 min) | Zeyad Osama | Claude settings → connectors → the *LabLend* custom connector (URL `https://lablend.duckdns.org/mcp`, header `Authorization: Bearer …` already set off-camera) → new chat → *"What are my upcoming LabLend bookings?"* then *"Which oscilloscopes are free Thursday 9–11?"* | Claude's tool-call blocks (`list_my_bookings`, `find_free_equipment`) and the answer |
| 3 | **Codex with the MCP server** (≈ 1.5 min) | Ahmed Wael | Terminal with `LABLEND_MCP_TOKEN` already exported (off-camera) → show `~/.codex/config.toml` (contains no token) → `codex` → `/mcp` → *"Use the lablend tools to search for multimeters"* | `/mcp` lists *lablend* with 9 tools; the tool call and result |
| 4 | **Rejected request** (≈ 30 s) | Haneen Ehab | Terminal: `curl -i -X POST https://lablend.duckdns.org/mcp -H 'Content-Type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'`, then again with `-H 'Authorization: Bearer wrong'` | `HTTP/1.1 401 Unauthorized` both times |
| 5 | Wrap-up (≈ 30 s) | Haneen Ehab | Show `docker logs lablend-mcp-1 --tail 10` on the server | one log line per tool call, no tokens |

After recording: revoke the tokens used in the video (API tokens page), then create new ones for any later use.

## 3. Azure bonus video: 5–8 minutes

The same stack on Azure (`docs/LabLend_Azure_Bonus_Report.pdf`). Before recording: `az login`, the VM running (`bash scripts/azure/03-vm.sh` starts it if it was deallocated), `bash scripts/azure/01-network.sh` if your IP changed, and the portal open on resource group `lablend-rg`. Hide the subscription ID and your e-mail address (blur in editing). The presenter split is a proposal.

| # | Segment | Proposed presenter | Show | Say (key points) |
|---|---|---|---|---|
| 1 | **Network** (≈ 1 min) | Zeyad Osama | Portal: VNet `lablend-vnet`, two subnets, NSG `lablend-web-nsg` rules. Terminal: `curl -I https://lablend-a360154e.denmarkeast.cloudapp.azure.com/health`, then `bash -c 'echo > /dev/tcp/9.205.24.93/5432'` (fails) | VNet = VPC, NSG = security group. 443/80 from the internet, 22 from the admin /32 only. The private subnet has no internet path. 5432, 8000 and 8001 are blocked (`azure-checks.md`). |
| 2 | **VM and Docker** (≈ 1 min) | Ahmed Wael | Portal: VM overview (B2s, static IP, DNS name). SSH: `~/lablend/scripts/server/dc ps`; the site in the browser | Same Compose images as on EC2; `dc` adds `compose.azure.yaml` because `STORAGE_BACKEND=azure`. Caddy gets a Let's Encrypt certificate for the Azure DNS name. |
| 3 | **Managed disk and snapshot** (≈ 1.5 min) | Ahmed Mohamed | Portal: data disk `lablend-data`, the snapshot. `docs/azure/evidence/disk-snapshot-restore.md` | PostgreSQL lives on a separate managed disk at `/data` = EBS. Incremental snapshot → new disk → attached at LUN 1 → throw-away PostgreSQL reads the same data. |
| 4 | **Blob Storage and SAS** (≈ 1 min) | Ahmed Sherif | Return equipment with a photo on the site; portal: container `photos`, blob versions; open the photo link, then show it expire or change one character → 403 | Blob = S3 object; versioning keeps the condition history. Shared keys are disabled, so links are user-delegation SAS signed through the managed identity. |
| 5 | **RBAC and managed identity** (≈ 1 min) | Haneen Ehab | Portal: VM → Identity → Azure role assignments. `azure-checks.md` RBAC section | Managed identity = LabRole, no keys on the VM. Blob Data Contributor only on `photos`; listing `admin-only` → 403; reading its own VM → 403. |
| 6 | **Automation (CLI)** (≈ 1 min) | Fatema Fathy | `scripts/azure/` in the editor; run `bash scripts/azure/07-inspect.sh` | Every resource is created by numbered, re-runnable Azure CLI scripts; evidence is generated by script. `99-teardown.sh` deletes the resource group. |
| 7 | **AWS vs Azure** (≈ 1 min) | Rahma Hamdy | Section 8 of the Azure report ("AWS vs Azure") | Service mapping, what was easier or harder (EU-only region policy, no shared keys, RBAC delay), cost of the VM vs EC2. |

After recording: `bash scripts/azure/99-teardown.sh` (deletes everything; the VM costs about $1.3/day).

## 4. Likely oral questions: short answers

| Question | Answer (and where to point) |
|---|---|
| Why EBS for the database but S3 for photos? | PostgreSQL needs a low-latency block device; photos are write-once objects read by URL. S3 adds versioning (the condition history), lifecycle and presigned sharing (`research.md` D3). |
| What happens to data if the EC2 instance is terminated? | The data volume has `DeleteOnTermination=false`, so it survives and can be attached to a new instance. Snapshots and S3 dumps are independent copies. |
| How does the app get S3 permissions without keys? | The instance profile (LabRole) gives temporary credentials through IMDSv2; boto3 picks them up automatically. Hop limit 2 lets containers reach the metadata service. |
| Why can't anyone reach the database? | The security group has no 5432 rule, and Compose publishes no port for `db`. Only containers on `lablend-net` can reach it. Tested from the internet: no connection. |
| What is the difference between a container layer, a Docker volume and EBS? | The writable layer disappears when the container is recreated. A named volume survives that but lives on the instance's root disk. EBS is a separate network block device that survives the instance and can be snapshotted. |
| How do you stop double bookings under concurrency? | A PostgreSQL exclusion constraint on (item, time range). The database rejects the overlap atomically (409). |
| What does the Elastic IP cost, and why use it? | $0.005/h, even while stopped (≈ $3.65/month). It keeps the DNS name and certificate valid across lab restarts. It needs instructor approval and is released by the teardown. |
| How would you make it highly available? | Two instances in two AZs behind an ALB, PostgreSQL on Multi-AZ RDS in the private subnets, sessions already stateless (signed cookies), files already on S3. |
| How is the MCP server secured? | A Bearer token is checked before any MCP message (401 otherwise). Each tool calls the app API with the caller's token, so scope and ownership rules apply. Port 8001 is not public; Caddy routes `/mcp`. |
| What is your recovery time and recovery point? | Container crash: 6–8 s, automatic. Database dump: RPO ≤ 24 h, restore about 6 s for our data size. Volume loss: restore the latest snapshot to a new volume, a few minutes. |
