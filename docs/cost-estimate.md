# LabLend: estimated AWS cost (R8)

**Type of evidence:** estimate. Unit prices are the published on-demand list prices for **us-east-1 (N. Virginia)**, Linux, from the AWS pricing pages (EC2, EBS, S3, VPC public IPv4, data transfer). The AWS Pricing API and Billing/Cost Explorer are blocked in the Learner Lab, so every unit price was **checked against the public AWS Price List** (the data behind the pricing pages and the AWS Pricing Calculator) with `scripts/check-prices.py` on **2026-12-18: all 8 unit prices match** (`docs/evidence/aws-prices.md`). Quantities were measured with the AWS CLI on 2026-12-05. Everything is paid from the Learner Lab credit; no personal payment is involved.

## Assumptions

- One **t3.small** instance (2 vCPU, 2 GiB), on-demand, no Savings Plan.
- Two **scenarios** for one month:
  - **Project month:** the instance runs only during lab sessions, about 15 sessions × 4 h = **60 h**. Learner Lab stops the instance when a session ends.
  - **Always on:** **730 h**, for comparison with a real production service.
- Storage is billed for the whole month, even while the instance is stopped.
- Measured quantities:
  - **EBS:** 8 GiB root + 10 GiB data volume, both gp3.
  - **Snapshot:** 0.12 GB of used blocks. Snapshots are incremental and bill only changed blocks.
  - **S3:** 44 KB across 8 object versions, plus daily backups of about 20 KB each, kept 14 days.
- **Traffic** is under 1 GB a month, inside the 100 GB/month free data-transfer-out allowance.

## Monthly estimate

| Item | Unit price | Project month (60 h) | Always on (730 h) |
|---|---|---|---|
| EC2 t3.small | $0.0208 / h | 60 h → **$1.25** | 730 h → **$15.18** |
| EBS gp3, 18 GiB (root 8 + data 10) | $0.08 / GiB-month | **$1.44** | **$1.44** |
| Public IPv4: Elastic IP | $0.005 / h, charged attached **or idle** | 730 h → **$3.65** | **$3.65** |
| EBS snapshot (0.12 GB used) | $0.05 / GB-month | **< $0.01** | **< $0.01** |
| S3 Standard storage (< 1 MB) | $0.023 / GB-month | **< $0.01** | **< $0.01** |
| S3 requests (~2,000 PUT/GET) | $0.005 / 1,000 PUT, $0.0004 / 1,000 GET | **< $0.01** | **< $0.01** |
| Data transfer out (< 1 GB) | first 100 GB/month free | **$0.00** | **$0.00** |
| CloudWatch basic metrics, status checks | free | **$0.00** | **$0.00** |
| DuckDNS name, Let's Encrypt certificate | free | **$0.00** | **$0.00** |
| **Total (with Elastic IP)** | | **≈ $6.35** | **≈ $20.30** |
| Total without the Elastic IP (auto-assigned public IP, charged only while running) | | ≈ $3.00 | ≈ $20.30 |

**Key observation:** in the project-month pattern the **Elastic IP costs more than the instance itself**, because an Elastic IP is billed every hour, even while the instance is stopped. It buys a fixed address, so the DNS name and HTTPS certificate survive restarts, but it needs instructor approval and must be released during cleanup.

## Cost decisions in the design

| Decision | Saving / reason |
|---|---|
| No NAT Gateway: the private subnet has no internet route, and nothing in it needs one | avoids about $0.045/h (≈ $32.85/month) plus $0.045/GB processed |
| gp3 instead of gp2 | about 20% cheaper per GiB with the same baseline performance |
| t3.small instead of a larger size | measured: 5 containers use about 225 MiB of 2 GiB RAM; CPU peaks briefly at about 50% while building images, otherwise under 15% (`aws-operations.md`) |
| Caddy and Let's Encrypt on the same instance instead of a load balancer + ACM | an Application Load Balancer would add about $16+/month |
| S3 lifecycle rules: reports expire after 30 days, backups after 14, failed multipart uploads after 1 | stops silent storage growth |
| Snapshots are incremental | the 10 GiB volume's snapshot bills about 0.12 GB |

## Potential hidden charges

| Risk | Why it is easy to miss | Control |
|---|---|---|
| Idle Elastic IP | billed even when the instance is stopped or terminated, until released | released by `99-teardown.sh` |
| Public IPv4 on a running instance | charged since 2024 on every public IPv4, not only Elastic IPs | counted in the table above |
| EBS data volume after termination | `DeleteOnTermination=false` on purpose, so it outlives the instance | deleted by `99-teardown.sh` (or kept on purpose with `--keep-data`) |
| Old snapshots | each test/backup snapshot keeps billing for its changed blocks | tagged `Project=lablend`; deleted by `99-teardown.sh` |
| S3 noncurrent versions | versioning keeps every overwritten photo; photo history grows by design | small (KB-sized test photos); reports and backups have lifecycle expiry |
| Data transfer above 100 GB/month, or between AZs/regions | not free | single AZ, single region, small traffic |
| NAT Gateway / load balancer, if added later | hourly plus per-GB charges | not used |
| CloudWatch Logs, custom metrics or alarms, if added | per-GB ingestion and per-alarm charges | not used: basic metrics and `docker logs` only |

## Cleanup

Use `scripts/aws/99-teardown.sh`:
- It is a dry run by default.
- `--yes` deletes everything.
- `--keep-data` deletes compute and network but keeps the data volume, snapshots and bucket.

`98-teardown-test.sh` tested it for real on a throwaway copy of the stack; the results and the full checklist are in `docs/evidence/aws-cleanup-test.md`. After cleanup, release the DuckDNS name and check the remaining credit on the Learner Lab page.
