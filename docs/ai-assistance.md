# AI-Assistance Declaration (working notes)

The project brief (§11) requires declaring and verifying any generative-AI assistance.
Keep this file updated as work progresses; it feeds the declaration in the final report.

| Date | Tool | What it helped with | How I verified / what I changed |
|---|---|---|---|
| 2026-12-05 | Claude (Claude Code) | Environment setup checks, project planning, repository scaffolding | Reviewed the plan against the brief; ran and checked every command |
| 2026-12-05 | Claude (Claude Code) | First draft of the Milestone A proposal and architecture diagram | [Describe what you reviewed, changed and verified — e.g. prices checked in the AWS Pricing Calculator] |
| 2026-12-05 | Claude (Claude Code) | Generated the first version of the application code, Dockerfile, compose.yaml and smoke test | Ran the smoke test (28/28 passed); [describe what you read, tested by hand and changed] |
| 2026-12-05 | Claude (Claude Code) | Docker measurement and check scripts (naive vs optimized image, crash recovery) | Results measured by running the scripts on my machine (`docs/evidence/docker-*.md`); [describe what you checked] |
| 2026-12-05 | Claude (Claude Code) | Web UI redesign (templates, CSS, animations) based on my earlier Architex site design | Reviewed screenshots of every page (desktop and mobile); smoke test 31/31 |
| 2026-12-05 | Claude (Claude Code) | AWS CLI scripts for VPC/security group, EC2 + EBS, deployment, S3, Elastic IP and HTTPS (Caddy) | Every resource read back from AWS into `docs/evidence/`; allowed/blocked paths tested from the internet; [describe what you checked in the AWS console] |
| 2026-12-05 | Claude (Claude Code) | Security and persistence tests: IAM AccessDenied, S3 public/HTTP/expired-link denial, EBS container/stop-start/snapshot-restore | Tests ran against the real AWS resources and produced the evidence files; [describe what you re-ran or inspected yourself] |
