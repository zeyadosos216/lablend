"""Application settings, read from environment variables.

Nothing secret is hard-coded: passwords, keys and bucket names come from the
environment (a local .env file for Docker Compose, never committed to Git).
"""

import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name, default)
    return value.strip() if isinstance(value, str) else value


def _required(name: str) -> str:
    value = _env(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


@dataclass(frozen=True)
class Settings:
    database_url: str
    secret_key: str
    timezone: ZoneInfo
    public_base_url: str
    storage_backend: str          # "local" (laptop), "s3" (AWS) or "azure" (Azure bonus)
    s3_bucket: str | None
    azure_account_url: str | None  # https://<account>.blob.core.windows.net
    azure_container: str
    aws_region: str
    local_storage_dir: str
    presign_seconds: int          # lifetime of shared download links
    seed_demo_data: bool
    demo_password: str | None


def load_settings() -> Settings:
    backend = (_env("STORAGE_BACKEND", "local") or "local").lower()
    if backend not in ("local", "s3", "azure"):
        raise RuntimeError("STORAGE_BACKEND must be 'local', 's3' or 'azure'")

    bucket = _env("S3_BUCKET") or None
    if backend == "s3" and not bucket:
        raise RuntimeError("S3_BUCKET is required when STORAGE_BACKEND=s3")

    azure_url = (_env("AZURE_STORAGE_ACCOUNT_URL") or "").rstrip("/") or None
    if backend == "azure" and not azure_url:
        raise RuntimeError("AZURE_STORAGE_ACCOUNT_URL is required when STORAGE_BACKEND=azure")

    secret = _required("SECRET_KEY")
    if len(secret) < 32:
        raise RuntimeError("SECRET_KEY must be at least 32 characters long")

    return Settings(
        database_url=_required("DATABASE_URL"),
        secret_key=secret,
        timezone=ZoneInfo(_env("APP_TIMEZONE", "Africa/Cairo") or "Africa/Cairo"),
        public_base_url=(_env("PUBLIC_BASE_URL", "http://localhost:8000") or "").rstrip("/"),
        storage_backend=backend,
        s3_bucket=bucket,
        azure_account_url=azure_url,
        azure_container=_env("AZURE_STORAGE_CONTAINER", "photos") or "photos",
        aws_region=_env("AWS_REGION", "us-east-1") or "us-east-1",
        local_storage_dir=_env("LOCAL_STORAGE_DIR", "/data/uploads") or "/data/uploads",
        presign_seconds=int(_env("PRESIGN_SECONDS", "300") or "300"),
        seed_demo_data=(_env("SEED_DEMO_DATA", "false") or "").lower() == "true",
        demo_password=_env("DEMO_PASSWORD") or None,
    )


settings = load_settings()
