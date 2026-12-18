"""Check the unit prices in docs/cost-estimate.md against the AWS Price List.

The Learner Lab blocks the AWS Pricing API (`aws pricing get-products`), so this
reads AWS's public Price List Bulk API over HTTPS instead: no credentials, no
AWS account, nothing is created or charged. The EC2 offer is large (~300 MB
CSV), so it is streamed and filtered row by row, never saved to disk.

    python scripts/check-prices.py          # writes docs/evidence/aws-prices.md

Expected: every "AWS price list" value matches the "Our estimate" column.
Exit code 1 if any price differs or cannot be found.
"""
import csv
import io
import json
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

BASE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{}/current/us-east-1/index.{}"
LOCATION = "US East (N. Virginia)"
OUT = Path(__file__).resolve().parent.parent / "docs" / "evidence" / "aws-prices.md"

# item -> (price used in docs/cost-estimate.md, unit)
OURS = {
    "ec2_t3_small": (0.0208, "per hour"),
    "ebs_gp3": (0.08, "per GB-month"),
    "ebs_snapshot": (0.05, "per GB-month"),
    "public_ipv4": (0.005, "per hour"),
    "nat_gateway": (0.045, "per hour"),
    "s3_standard": (0.023, "per GB-month (first 50 TB)"),
    "s3_put": (0.005, "per 1,000 PUT/COPY/POST/LIST"),
    "s3_get": (0.0004, "per 1,000 GET"),
}
LABELS = {
    "ec2_t3_small": "EC2 t3.small, Linux, shared tenancy, on-demand",
    "ebs_gp3": "EBS gp3 storage",
    "ebs_snapshot": "EBS snapshot storage (standard tier)",
    "public_ipv4": "Public IPv4 address (Elastic IP, in use or idle)",
    "nat_gateway": "NAT Gateway hour (not used; avoided cost)",
    "s3_standard": "S3 Standard storage",
    "s3_put": "S3 PUT/COPY/POST/LIST requests",
    "s3_get": "S3 GET requests",
}


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "lablend-price-check"})
    return urllib.request.urlopen(req, timeout=120)


def ec2_prices():
    """Stream the EC2 CSV and keep the four rows we need (NAT Gateway is billed under EC2)."""
    found, meta = {}, {}
    with get(BASE.format("AmazonEC2", "csv")) as resp:
        lines = io.TextIOWrapper(resp, encoding="utf-8", newline="")
        for _ in range(5):                       # metadata lines before the header
            key, value = next(csv.reader([lines.readline()]))
            meta[key] = value
        for row in csv.DictReader(lines):
            if row["TermType"] != "OnDemand" or row["Location"] != LOCATION:
                continue
            fam, price = row["Product Family"], float(row["PricePerUnit"])
            if (fam == "Compute Instance" and row["Instance Type"] == "t3.small"
                    and row["Operating System"] == "Linux" and row["Tenancy"] == "Shared"
                    and row["Pre Installed S/W"] == "NA" and row["CapacityStatus"] == "Used"
                    and row["License Model"] == "No License required"):
                found["ec2_t3_small"] = price
            elif fam == "Storage" and row["Volume API Name"] == "gp3" and row["usageType"] == "EBS:VolumeUsage.gp3":
                found["ebs_gp3"] = price
            elif fam == "Storage Snapshot" and row["usageType"] == "EBS:SnapshotUsage":
                found["ebs_snapshot"] = price
            elif fam == "NAT Gateway" and row["usageType"].endswith("NatGateway-Hours"):
                found["nat_gateway"] = price
            if len(found) == 4:
                break
    return found, meta.get("Publication Date", "?")


def json_offer(service):
    with get(BASE.format(service, "json")) as resp:
        offer = json.load(resp)
    prices = {}  # sku -> list of (beginRange, price)
    for sku, terms in offer["terms"].get("OnDemand", {}).items():
        for term in terms.values():
            for dim in term["priceDimensions"].values():
                prices.setdefault(sku, []).append((float(dim["beginRange"]), float(dim["pricePerUnit"]["USD"])))
    return offer, prices


def first_tier(prices, sku):
    return sorted(prices[sku])[0][1]


def vpc_prices():
    offer, prices = json_offer("AmazonVPC")
    found = {}
    for sku, prod in offer["products"].items():
        usage = prod["attributes"].get("usagetype", "").split("-", 1)[-1]   # drop the "USE1-" region prefix
        if usage in ("PublicIPv4:InUseAddress", "PublicIPv4:IdleAddress") and sku in prices:
            found.setdefault("public_ipv4_" + usage.split(":")[1], first_tier(prices, sku))
    # Our estimate uses one price for both states; record it only if they agree.
    inuse, idle = found.pop("public_ipv4_InUseAddress", None), found.pop("public_ipv4_IdleAddress", None)
    if inuse is not None and inuse == idle:
        found["public_ipv4"] = inuse
    return found, offer.get("publicationDate", "?")


def s3_prices():
    offer, prices = json_offer("AmazonS3")
    found = {}
    for sku, prod in offer["products"].items():
        a = prod["attributes"]
        usage = a.get("usagetype", "")
        if sku not in prices:
            continue
        if usage == "TimedStorage-ByteHrs" and a.get("volumeType") == "Standard":
            found["s3_standard"] = first_tier(prices, sku)
        elif usage == "Requests-Tier1":
            found["s3_put"] = round(first_tier(prices, sku) * 1000, 6)   # list price is per request
        elif usage == "Requests-Tier2":
            found["s3_get"] = round(first_tier(prices, sku) * 1000, 6)
    return found, offer.get("publicationDate", "?")


def main():
    started = time.time()
    results, published = {}, {}
    for name, fn in (("AmazonEC2", ec2_prices), ("AmazonVPC", vpc_prices), ("AmazonS3", s3_prices)):
        print(f"reading {name} price list ...", flush=True)
        found, pub = fn()
        results.update(found)
        published[name] = pub

    rows, ok = [], True
    for key, (ours, unit) in OURS.items():
        aws = results.get(key)
        match = aws is not None and abs(aws - ours) < 1e-9
        ok &= match
        shown = "not found" if aws is None else f"${aws:g}"
        rows.append(f"| {LABELS[key]} | ${ours:g} {unit} | {shown} | {'**match**' if match else '**DIFFERENT**'} |")

    text = "\n".join([
        "# AWS unit prices checked against the AWS Price List (R8)",
        "",
        f"**Type of evidence:** measured. Generated by `scripts/check-prices.py` on {datetime.now():%Y-%m-%d %H:%M} "
        f"in {time.time() - started:.0f} s. Region **us-east-1**, on-demand. Source: the public AWS Price List Bulk API "
        "(`pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<service>/current/us-east-1/`), the same data the AWS pricing "
        "pages and the AWS Pricing Calculator use. The Learner Lab blocks the Pricing API itself, so no lab credentials were used.",
        "",
        "Price list publication dates: " + ", ".join(f"{k} {v}" for k, v in published.items()) + ".",
        "",
        "| Item | Our estimate (`cost-estimate.md`) | AWS price list | Result |",
        "|---|---|---|---|",
        *rows,
        "",
        f"**Result: {'all unit prices match' if ok else 'at least one price differs - update cost-estimate.md and the report'}.** "
        "Free items (data transfer out under 100 GB/month, CloudWatch basic metrics, DuckDNS, Let's Encrypt) are not in the price list check.",
        "",
    ])
    OUT.write_text(text, encoding="utf-8")
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
