# LabLend: research and engineering decisions

Each decision lists the options considered, the choice, why, and the evidence behind it. Decisions D1–D5 are the core ones the report discusses (the brief asks for at least three). D2 and D4 are backed by our own measurements. Prices are AWS on-demand list prices for us-east-1, rechecked against the pricing pages on 2026-12-05.

## D1. Hosting model: one EC2 instance running Docker Compose

| Option | For | Against |
|---|---|---|
| **EC2 + Docker Compose (chosen)** | full control of the host, network and storage; the same `compose.yaml` runs locally and on AWS; cheapest always-on option | we patch the OS and run the containers ourselves; single instance = single point of failure |
| ECS on Fargate | no servers to manage; per-task IAM roles | the course requires EC2; EBS-backed PostgreSQL on Fargate is awkward; more services to configure (task definitions, ALB) |
| Elastic Beanstalk | quick start | hides the networking and instance setup that this course must show; limited Learner Lab permissions |
| RDS for PostgreSQL instead of a database container | managed backups, Multi-AZ | a separate hourly instance charge plus storage, on top of EC2 [R6]; the brief asks for EBS persistence to be shown; Learner Lab limits |

**Decision:** one t3.small EC2 instance (2 vCPU, 2 GiB) with Docker Compose.

**Why:** it meets R1/R4 directly and keeps the cost at about $1.25 for a 60-hour lab month (`docs/cost-estimate.md`). The same stack can be tested locally first.

**Evidence that t3.small is enough:**
- Five containers use about 225 MiB of the 2 GiB RAM.
- CPU is under 15% in normal use and peaks briefly at about 50% while images are being built (`docs/evidence/aws-operations.md`).

**Accepted limitation:** no high availability. Recovery relies on restart policies, snapshots and backups (D5). This is reasonable for a lab tool, and it is stated in the report.

## D2. Container image design (measured experiment)

| Option | Image size | Rebuild after a 1-line code change | Runs as |
|---|---|---|---|
| Naive: `python:3.12`, one stage, `COPY . .` first (`docs/experiments/Dockerfile.naive`) | 1924 MB | 81.3 s | root |
| **Optimized: multi-stage, `python:3.12-slim`, dependencies installed before the code is copied, non-root user (chosen)** | **453 MB** | **2.4 s** | uid 10001 |

**Decision:** multi-stage build on a slim base, with dependency-layer caching and a non-root user. Docker's documentation recommends multi-stage builds to keep build tools out of the final image [R9], and ordering layers from least- to most-frequently changed so the cache is reused [R10].

**Measured result:**
- The image is 76% smaller (measured 2026-12-19, `docs/evidence/docker-measurements.md`). Both images grew by about 100 MB since the first measurement on 2026-12-05 (351 MB vs 1808 MB), when the Azure Blob and model-provider SDKs were added; the ratio stayed about the same.
- Rebuilds after a code change are about 34× faster.
- A compromised process does not run as root.

Source: `scripts/measure-docker.ps1` → `docs/evidence/docker-measurements.md`.

## D3. Data placement: PostgreSQL on a separate EBS volume, files on S3

| Data | Options | Chosen | Reason |
|---|---|---|---|
| Database (bookings, users, tokens) | container writable layer, Docker named volume, EBS volume, RDS | **bind mount on a separate 10 GiB gp3 EBS volume** (`/data`), `DeleteOnTermination=false` | needs block storage with low latency and POSIX semantics. A separate volume outlives the instance and can be snapshotted on its own. gp3 gives 3,000 IOPS baseline at about 20% less per GiB than gp2 [R1, R18] |
| Condition photos, CSV reports, database dumps | EBS, S3 | **S3** (private, versioned, SSE-S3) | write-once objects that are read by URL. S3 Versioning gives the condition history for free: each return overwrites `equipment/<id>/condition`, and earlier versions stay retrievable [R3]. Presigned URLs share one object for a few minutes without making anything public [R4], and Block Public Access stays on [R5] |

**Evidence:**
- **Containers recreated, EC2 stop/start, snapshot restored:** in all three tests the database fingerprint was identical (`docs/evidence/aws-ebs-persistence.md`).
- **Photos:** six S3 versions of one condition object (one per return); a presigned link worked, then returned 403 once expired; anonymous access returned 403 (`docs/evidence/aws-s3-iam.md`).

**Why not one store for everything?**
- Keeping photos on EBS would make them part of database backups and the instance's disk.
- Keeping them on S3 means versioning, lifecycle rules and access policies come from the service rather than from our code.
- PostgreSQL cannot run on S3.

## D4. HTTPS and a stable address: Caddy on the instance + Elastic IP + DuckDNS

| Option | Monthly cost | For | Against |
|---|---|---|---|
| **Caddy reverse proxy on the instance + Let's Encrypt (chosen)** | $0 | automatic certificate issue and renewal [R12], HTTP→HTTPS redirect, one config file in the repository | TLS ends on the single instance |
| Application Load Balancer + ACM certificate | about $16.4+ (fixed hourly charge plus LCUs) [R11] | managed TLS, health checks, room for multiple instances | more than the whole rest of the stack; ACM needs a domain we control for DNS validation |
| Nginx + certbot | $0 | widely used | renewal timer and config to maintain by hand |

**Address:**
- In the Learner Lab, a stopped and restarted instance gets a new public IP, which breaks DNS and the certificate.
- An **Elastic IP** keeps the address fixed [R8]. It costs $0.005/h, including while the instance is stopped [R13], and it needs instructor approval under the brief.
- **DuckDNS** provides a free name for it, so Let's Encrypt can issue a trusted certificate.

**Measured (`docs/evidence/aws-https.md`):**
- HTTP returns a 308 redirect to HTTPS.
- TLS 1.0/1.1 are refused; TLS 1.2/1.3 are accepted.
- The certificate verifies.
- Session cookies are `Secure` and `HttpOnly`.
- The app port (8000) and the database port (5432) are not reachable from the internet.

## D5. Backup and recovery: EBS snapshots and logical dumps to S3

| Option | Recovers from | Restore granularity | Tested |
|---|---|---|---|
| EBS snapshot of `/data` (incremental, block level) [R2] | lost or corrupted volume, bad deployment | whole volume | snapshot → new volume → scratch PostgreSQL: data identical |
| **`pg_dump` custom-format archive every 24 h + after each start, to S3 `backups/` (backup sidecar)** [R16] | accidental deletes, logical corruption; volume or AZ loss (S3 is regional and multi-AZ) | whole database or single tables | archive verified with `pg_restore --list` before upload; restored into a scratch database: fingerprint identical |
| RDS automated backups | point-in-time recovery | to the second | not available: no RDS (D1) |

**Decision:** use both.
- The snapshot is the fast "whole server" restore.
- The dump is small (about 20 KB), portable between PostgreSQL versions, and stored off the instance.
- A lifecycle rule expires dumps after 14 days, which bounds the cost.

**Measured result:** recovery point is at most 24 h for the dump, or the last snapshot. Recovery time is minutes. See `docs/evidence/aws-backup.md` and `aws-ebs-persistence.md`.

## D6. Credentials: instance role (LabRole) instead of access keys

The app reaches S3 with temporary credentials that the EC2 instance profile provides through IMDSv2 [R6a, R7]. No access key exists in the code, the image, the `.env` or the repository.
- **IMDSv2 required:** blocks the SSRF-style metadata theft that IMDSv1 allows.
- **Hop limit set to 2:** containers can still reach the metadata service.
- **Least privilege:** LabRole calling `iam:CreateUser` gets AccessDenied (`docs/evidence/aws-s3-iam.md`).

This follows the Well-Architected security pillar's advice to use temporary credentials and grant least privilege [R20].

## D7. Database protections in PostgreSQL, not only in Python

Two students clicking "Book" at the same moment must not both succeed. A Python check-then-insert has a race window. LabLend adds a PostgreSQL **exclusion constraint** instead, `EXCLUDE USING gist (equipment_id WITH =, tstzrange(start_at, end_at) WITH &&)`, for pending or approved bookings [R17]. The database refuses the second overlapping row atomically. The smoke test checks that a double booking returns 409.

## D8. MCP server calls the application's API, not the database (bonus)

| Option | For | Against |
|---|---|---|
| **MCP server → LabLend REST API with the caller's token (chosen)** | one place for permissions, ownership and validation; the database stays reachable only by the app | an extra HTTP hop (about 20–35 ms per tool call, measured in `docs/evidence/mcp-server.md`) |
| MCP server → PostgreSQL directly | one hop fewer | duplicates every rule and needs database credentials in a second container |

**Transport:** Streamable HTTP at `/mcp` behind Caddy on port 443 [R19].
- **Stateless mode:** each request is authenticated on its own.
- **No token, or an invalid one:** HTTP 401.
- **Per-user scope:** a student's token never reaches another student's bookings. Tested in `tests/mcp_test.py`: 22/22 checks pass.

## D9. Network: no NAT Gateway

The private subnet has no route to the internet. Nothing runs there yet, but it shows where a managed database would go. A NAT Gateway would cost about $0.045/h (about $33/month) plus $0.045/GB [R10a]; nothing in our design needs outbound access from a private subnet.

## References

- [R1] AWS, *Amazon EBS volume types*. https://docs.aws.amazon.com/ebs/latest/userguide/ebs-volume-types.html
- [R2] AWS, *Amazon EBS snapshots*. https://docs.aws.amazon.com/ebs/latest/userguide/ebs-snapshots.html
- [R3] AWS, *Retaining multiple versions of objects with S3 Versioning*. https://docs.aws.amazon.com/AmazonS3/latest/userguide/Versioning.html
- [R4] AWS, *Sharing objects with presigned URLs*. https://docs.aws.amazon.com/AmazonS3/latest/userguide/ShareObjectPreSignedURL.html
- [R5] AWS, *Blocking public access to your Amazon S3 storage*. https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-control-block-public-access.html
- [R6] AWS, *Amazon RDS for PostgreSQL pricing*. https://aws.amazon.com/rds/postgresql/pricing/
- [R6a] AWS, *IAM roles for Amazon EC2*. https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/iam-roles-for-amazon-ec2.html
- [R7] AWS, *Use the Instance Metadata Service to access instance metadata*. https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-service.html
- [R8] AWS, *Elastic IP addresses*. https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/elastic-ip-addresses-eip.html
- [R9] Docker, *Multi-stage builds*. https://docs.docker.com/build/building/multi-stage/
- [R10] Docker, *Docker build cache*. https://docs.docker.com/build/cache/
- [R10a] AWS, *Amazon VPC pricing* (NAT Gateway). https://aws.amazon.com/vpc/pricing/
- [R11] AWS, *Elastic Load Balancing pricing*. https://aws.amazon.com/elasticloadbalancing/pricing/
- [R12] Caddy, *Automatic HTTPS*. https://caddyserver.com/docs/automatic-https
- [R13] AWS News Blog, *New – AWS Public IPv4 Address Charge + Public IP Insights*. https://aws.amazon.com/blogs/aws/new-aws-public-ipv4-address-charge-public-ip-insights/
- [R14] AWS, *EC2 On-Demand Instance pricing*. https://aws.amazon.com/ec2/pricing/on-demand/
- [R15] Docker, *Control startup and shutdown order in Compose*. https://docs.docker.com/compose/how-tos/startup-order/
- [R16] PostgreSQL 16 documentation, *pg_dump*. https://www.postgresql.org/docs/16/app-pgdump.html
- [R17] PostgreSQL 16 documentation, *5.4 Constraints* (exclusion constraints). https://www.postgresql.org/docs/16/ddl-constraints.html
- [R18] AWS, *Amazon EBS pricing*. https://aws.amazon.com/ebs/pricing/
- [R19] Model Context Protocol specification, *Transports* (Streamable HTTP). https://modelcontextprotocol.io/specification/2025-06-18/basic/transports
- [R20] AWS Well-Architected Framework, *Security pillar*. https://docs.aws.amazon.com/wellarchitected/latest/security-pillar/welcome.html
