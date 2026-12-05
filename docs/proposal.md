# LabLend — Lab Equipment Booking on AWS
### CSE363 Cloud Computing · Milestone A: Proposal and Architecture

| | |
|---|---|
| **Student** | [Full name] — [Student ID] |
| **Repository** | https://github.com/zeyadosos216/lablend (private; access granted to the teaching team) |
| **Date** | [Submission date] |

---

## 1. Problem statement

In many university labs, shared equipment such as oscilloscopes, Arduino kits, multimeters and soldering stations is lent using paper sign-out sheets or direct messages to the lab technician. Students cannot see what is available before walking to the lab, the same item can be promised to two people, and when an item comes back damaged there is no record of who used it last or what condition it was in.

**LabLend** is a web application that lets students find and book lab equipment by time slot and return it with a photo of its condition, giving technicians a live view of availability, overdue items and each item's damage history.

## 2. Intended users

| User | Needs |
|---|---|
| **Students** | See what equipment exists and when it is free; book a time slot; return items quickly; view and cancel their own bookings. |
| **Lab technicians** | Manage the equipment list; approve bookings for high-value items; see overdue returns; review an item's condition history; export usage reports. |

## 3. Key user workflows

**W1 — Find and book equipment.** A student searches by name or category (for example "oscilloscope"), sees which units are free for a chosen time slot, and books one. The booking is saved in the database. High-value items enter a *pending* state until a technician approves them. If nothing is free, the student can join a waitlist.

**W2 — Return equipment with a condition photo.** At the end of a booking the student (or technician) scans the item's QR label, marks it returned and uploads a photo of its condition. The photo is stored in Amazon S3 under the same key for that item, so **S3 versioning keeps the item's full condition history**: a technician can compare how the item looked before and after each booking.

Supporting functions: view/cancel my bookings, overdue detection, technician dashboard, and a weekly usage report exported as CSV to S3 and shared through a short-lived presigned URL.

**Why this application needs the cloud services required by the brief**
- *Persistent data* (users, equipment, bookings, waitlist) → PostgreSQL, with its data files on an **EBS** volume.
- *Files* (condition photos, exported reports, database backups) → **S3**, because they are write-once/read-many objects that need versioning and controlled sharing, not low-latency block access.

## 4. Initial architecture

![LabLend initial architecture](diagrams/architecture-v1.png)

**Components.** One EC2 instance (t3.small, Amazon Linux 2023) in the public subnet of a custom VPC runs a Docker Compose stack:

| Container | Purpose | Port exposure |
|---|---|---|
| `caddy` | Reverse proxy; terminates HTTPS with a free Let's Encrypt certificate | 80, 443 published |
| `app` | FastAPI application: web UI, REST API, business rules, S3 access | internal only |
| `db` | PostgreSQL 16; data files bind-mounted to the EBS volume (`/data/postgres`) | **not published** |
| `backup` | Nightly `pg_dump` uploaded to S3 (`backups/`) | none |
| `mcp` *(bonus)* | MCP server exposing booking tools to AI clients; calls the `app` API, never the database | internal, via `caddy` at `/mcp` |

**Network design.**

| Resource | Value | Reason |
|---|---|---|
| VPC | `10.0.0.0/16` | Private address space with room for more subnets |
| Public subnet | `10.0.1.0/24`, us-east-1a, route `0.0.0.0/0 → IGW` | Hosts the EC2 instance so users can reach it and it can pull images |
| Private subnet | `10.0.2.0/24`, us-east-1a, **no IGW route**, no NAT Gateway | Reserved for internal-tier resources; documents the isolated tier |
| Internet Gateway | attached to the VPC | Only entry/exit path for the public subnet |

**Security group `lablend-web-sg` (inbound).**

| Port | Source | Why |
|---|---|---|
| 443/TCP | 0.0.0.0/0 | HTTPS to the application |
| 80/TCP | 0.0.0.0/0 | Let's Encrypt certificate challenge; redirects to HTTPS |
| 22/TCP | my public IP `/32` only | SSH administration |
| 5432 (DB) | **no rule** | Database is never reachable from the internet |

The database is therefore isolated at two levels: its container port is not published to the host, and the security group has no rule for it.

**Identity.** The EC2 instance uses the pre-provisioned **LabInstanceProfile (LabRole)**, so the application gets temporary credentials automatically; no access keys are stored on the server or in Git.

## 5. Preliminary AWS cost estimate

Region **us-east-1**, on-demand list prices *(estimated; to be confirmed with the AWS Pricing Calculator)*. The Learner Lab stops the instance at the end of each session, so runtime is limited.

| Resource | Assumption | Unit price | Estimated cost |
|---|---|---|---|
| EC2 t3.small | 60 running hours during the project | $0.0208 / hour | $1.25 |
| Public IPv4 address | only while the instance runs (60 h) | $0.005 / hour | $0.30 |
| EBS gp3 (8 GB root + 10 GB data) | 18 GB for one month | $0.08 / GB-month | $1.44 |
| EBS snapshots | ~2 GB of changed blocks | $0.05 / GB-month | $0.10 |
| S3 Standard | < 1 GB, a few thousand requests | $0.023 / GB-month | < $0.05 |
| Data transfer out | < 1 GB (within free monthly allowance) | — | $0.00 |
| DuckDNS domain, Let's Encrypt certificate | free services | — | $0.00 |
| **Total** | | | **≈ $3.15 / month** |

**Worst case:** if the instance ran 24/7 for a month, EC2 + public IPv4 would cost about $19, plus ~$1.50 storage (≈ $21). **Deliberately avoided:** NAT Gateway (≈ $33/month before data charges) and Elastic IPs (charged when idle) unless approved.

## 6. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Lab sessions end after 4 hours and the instance stops | Demo or work interrupted | Fully scripted deployment (`infra/bootstrap.sh`); all code and evidence kept in Git |
| Public IP changes after each restart | Domain and HTTPS break | Script that updates the DuckDNS record with the new IP after each start |
| IAM role/user creation is restricted | Cannot write custom least-privilege policies | Use LabRole; document its policy; build the IAM matrix on it; record an `AccessDenied` test |
| EBS snapshot restore or CloudWatch may be restricted | Recovery/monitoring evidence incomplete | Capture the error; use the pre-approved alternatives (docker stats, status checks) or an instructor-approved plan |
| Lab credit runs out | Resources unavailable | Small instance size, stop when idle, cleanup checklist, check credit each session |
| Workload of a single student (see §7) | Schedule pressure | Phased plan below; core requirements before any bonus work |

## 7. Team members and responsibilities

I am currently working **individually** and covering all six lead areas; team allocation will be confirmed with the teaching team, and this section will be updated if I join a team.

| Lead area (brief §3) | Member |
|---|---|
| 1. Solution architect / researcher | [Full name] |
| 2. AWS compute & networking | [Full name] |
| 3. Identity & storage | [Full name] |
| 4. Docker & deployment | [Full name] |
| 5. Automation & cost | [Full name] |
| 6. Testing & documentation | [Full name] |

## 8. Plan

| Week | Deliverable |
|---|---|
| 11 | This proposal; repository and tooling set up |
| 12 | Working application and multi-container Docker setup locally; VPC and EC2 created by AWS CLI script |
| 13 | **Milestone B:** local stack demo, Dockerfile/Compose, EC2/VPC evidence; deployment on EC2 with EBS and S3 |
| 14 | **Milestone C:** HTTPS, backup/restore, failure drill, tests T1–T8, report, README; MCP server and AI agent (bonus) |
