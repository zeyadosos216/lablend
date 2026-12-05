# Contribution Log

Required by the project brief (§3): member, task, date, commit/evidence.

| Date | Member | Area | Task | Commit / Evidence |
|---|---|---|---|---|
| 2026-12-05 | zeyadosos216 | Setup | Installed and verified tooling: Git, Docker Desktop + Compose, Python, AWS CLI v2, GitHub CLI | `docs/evidence/` |
| 2026-12-05 | zeyadosos216 | Architecture | Selected project topic (LabLend) and feature set | — |
| 2026-12-05 | zeyadosos216 | Documentation | Created repository structure, .gitignore, README, contribution log | initial commit |
| 2026-12-05 | zeyadosos216 | Architecture | Milestone A proposal (2-page Word) and initial architecture diagram | `docs/LabLend_Proposal_MilestoneA.docx`, `docs/diagrams/architecture-v1.svg` |
| 2026-12-05 | zeyadosos216 | Application | LabLend app: data model, booking rules, return with photo, waitlist, technician dashboard, API + tokens | `app/lablend/` |
| 2026-12-05 | zeyadosos216 | Docker | Multi-stage non-root Dockerfile, compose.yaml (app + db, health checks, restart policy, internal DB) | `app/Dockerfile`, `compose.yaml` |
| 2026-12-05 | zeyadosos216 | Testing | End-to-end smoke test: 28/28 checks passed locally; DB exclusion constraint verified | `tests/smoke_test.py` |
| 2026-12-05 | zeyadosos216 | Documentation | Proposal rewritten in course-document format (cover, objectives, R1–R8 mapping, plan); reusable Word/PDF build script | `docs/source/proposal.html`, `scripts/build-doc.ps1` |
| 2026-12-05 | zeyadosos216 | Docker | Measured naive vs optimized image (81% smaller, rebuild 2.2 s vs 34.6 s, non-root); Docker checks C1-C5 incl. crash recovery in 7.5 s | `docs/evidence/docker-measurements.md`, `docs/evidence/docker-checks.md` |
| 2026-12-05 | zeyadosos216 | Frontend | Redesigned UI: icons, hero search, toasts, transitions and animations (reduced-motion aware), responsive layout; smoke test made repeatable and extended to 31 checks incl. page rendering | `app/lablend/static/`, `app/lablend/templates/`, `docs/screenshots/` |
| 2026-12-05 | zeyadosos216 | AWS networking | Created VPC, public/private subnets, IGW, route tables and security group with an idempotent AWS CLI script; evidence read back from AWS | `scripts/aws/01-network.sh`, `docs/evidence/aws-network.md` |
| 2026-12-05 | zeyadosos216 | AWS compute & storage | Launched EC2 t3.small with LabInstanceProfile and IMDSv2, separate 10 GiB EBS volume at /data, deployed LabLend; smoke test 31/31 over the internet; ports 5432/8000 verified blocked | `scripts/aws/03-ec2.sh`, `scripts/aws/04-deploy.sh`, `docs/evidence/aws-ec2.md` |
| 2026-12-05 | zeyadosos216 | Frontend | Rebuilt the UI in the Architex design language: blueprint-grid hero with a self-drawing lab-bench illustration, sliding category tabs, card reveals, animated availability result, smooth return panel, wordmark footer | `app/lablend/static/`, `app/lablend/templates/`, `scripts/design/hero_art.py`, `docs/screenshots/` |
| 2026-12-05 | zeyadosos216 | AWS storage | Private S3 bucket (Block Public Access, versioning, SSE-S3, HTTPS-only policy, lifecycle) and switched the app to S3 via the instance role; IMDSv2 hop limit 2 for containers | `scripts/aws/06-s3.sh` |
| 2026-12-05 | zeyadosos216 | AWS security | Access tests: anonymous, plain-HTTP and expired-link requests denied; LabRole `iam:CreateUser` denied; no keys on the server | `scripts/aws/07-inspect-s3-iam.sh`, `docs/evidence/aws-s3-iam.md` |
| 2026-12-05 | zeyadosos216 | AWS storage | EBS persistence tests: containers recreated, EC2 stop/start, snapshot restored into a scratch database | `scripts/aws/08-ebs-persistence.sh`, `docs/evidence/aws-ebs-persistence.md` |
| 2026-12-05 | zeyadosos216 | AWS networking & security | HTTPS: Elastic IP, DuckDNS name, Caddy reverse proxy with automatic Let's Encrypt certificate, HTTP→HTTPS redirect, security headers, Secure cookies; app port moved to loopback; smoke test 31/31 over HTTPS | `scripts/aws/09-https.sh`, `scripts/aws/10-inspect-https.sh`, `compose.https.yaml`, `caddy/Caddyfile`, `docs/evidence/aws-https.md` |
| 2026-12-05 | zeyadosos216 | AWS backup & recovery | Backup sidecar (pg_dump → S3 after every start and every 24 h, 14-day lifecycle); restore into a scratch database matched the live data | `backup/`, `compose.ec2.yaml`, `scripts/aws/11-backup-restore.sh`, `docs/evidence/aws-backup.md` |
| 2026-12-05 | zeyadosos216 | Operations | EC2 status checks, CloudWatch metrics, container health/stats/logs; failure scenarios: database outage (503 → recovered in 8 s) and app crash (502 → recovered in 3 s) | `scripts/aws/12-inspect-ops.sh`, `docs/evidence/aws-operations.md` |
| 2026-12-05 | zeyadosos216 | Cost & cleanup | Cost estimate with assumptions and hidden charges; teardown script (dry run by default) tested for real on a throw-away stack: all resources deleted in 86 s, live stack untouched | `docs/cost-estimate.md`, `scripts/aws/99-teardown.sh`, `scripts/aws/98-teardown-test.sh`, `docs/evidence/aws-cleanup-test.md` |
| 2026-12-05 | zeyadosos216 | Documentation | README: architecture, AWS deployment steps, evidence index, troubleshooting, operations, teardown | `README.md` |
