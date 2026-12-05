# LabLend — Lab Equipment Booking on AWS

LabLend lets university students find and book lab equipment (oscilloscopes, Arduino kits, multimeters, …) by time slot, and return it with a condition photo. Lab technicians manage the inventory, approve bookings for high-value items, and track damage history and overdue returns.

> CSE363 Cloud Computing Project — Alamein International University

## Status

| Phase | Description | Status |
|---|---|---|
| 0 | Tooling and repository setup | ✅ Done |
| 1 | Proposal (Milestone A) | ⏳ In progress |
| 2–3 | Application + Docker (local) | ⬜ |
| 4–6 | AWS: VPC, EC2, EBS, S3, IAM | ⬜ |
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

## Sections to be completed

Prerequisites · Local startup · AWS deployment · Testing · Troubleshooting · Teardown · MCP server and connectors
