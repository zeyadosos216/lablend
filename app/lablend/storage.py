"""Object storage for photos and reports.

Three interchangeable backends with the same interface:

* S3Storage    — used on AWS. Objects go to a private S3 bucket with
                 versioning enabled; credentials come from the EC2 instance
                 role (no access keys in code or config). Users get access
                 through short-lived presigned URLs.
* AzureBlobStorage — used on the Azure VM (bonus). Same behaviour on Blob
                 Storage: blob versioning, managed identity, user-delegation SAS.
* LocalStorage — used on a laptop without AWS. Mimics the same behaviour
                 (versions + expiring links) using a folder on disk.
"""

import json
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from itsdangerous import BadSignature, URLSafeTimedSerializer

from .config import settings


@dataclass
class ObjectVersion:
    version_id: str
    last_modified: datetime
    size: int


class Storage:
    def put(self, key: str, data: bytes, content_type: str, metadata: dict[str, str] | None = None) -> str:
        """Store an object and return its version id."""
        raise NotImplementedError

    def list_versions(self, key: str) -> list[ObjectVersion]:
        """All versions of one object, newest first."""
        raise NotImplementedError

    def presign(self, key: str, version_id: str | None = None, filename: str | None = None) -> str:
        """A temporary download URL (valid for settings.presign_seconds)."""
        raise NotImplementedError


class S3Storage(Storage):
    def __init__(self, bucket: str, region: str):
        import boto3  # imported here so local mode does not need AWS at all
        from botocore.config import Config

        self.bucket = bucket
        # Credentials come from the EC2 instance role (LabRole) - never from keys in files.
        # SigV4 + regional endpoint so presigned photo links work in every region.
        self.client = boto3.client(
            "s3", region_name=region,
            config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}, retries={"mode": "standard"}),
        )

    def put(self, key, data, content_type, metadata=None):
        response = self.client.put_object(
            Bucket=self.bucket, Key=key, Body=data, ContentType=content_type, Metadata=metadata or {}
        )
        return response.get("VersionId") or "null"

    def list_versions(self, key):
        versions: list[ObjectVersion] = []
        paginator = self.client.get_paginator("list_object_versions")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=key):
            for v in page.get("Versions", []):
                if v["Key"] == key:
                    versions.append(ObjectVersion(v["VersionId"], v["LastModified"], v["Size"]))
        return sorted(versions, key=lambda v: v.last_modified, reverse=True)

    def presign(self, key, version_id=None, filename=None):
        params = {"Bucket": self.bucket, "Key": key}
        if version_id and version_id != "null":
            params["VersionId"] = version_id
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
        return self.client.generate_presigned_url("get_object", Params=params, ExpiresIn=settings.presign_seconds)


class AzureBlobStorage(Storage):
    """Azure bonus: the same contract as S3Storage, on Azure Blob Storage.

    S3 -> Azure mapping: bucket -> container, object versions -> blob versioning,
    instance role (LabRole) -> the VM's system-assigned managed identity,
    presigned URL -> user-delegation SAS (signed with a key obtained by the identity,
    so no storage account key exists anywhere in the app or its config).
    """

    def __init__(self, account_url: str, container: str):
        # Imported here so the other backends do not need the Azure SDK at all.
        from azure.identity import ManagedIdentityCredential
        from azure.storage.blob import BlobServiceClient

        self.container = container
        # Credentials come only from the VM's managed identity (IMDS) - never from keys or connection strings.
        self.service = BlobServiceClient(account_url, credential=ManagedIdentityCredential())
        self.client = self.service.get_container_client(container)
        self._delegation_key = None
        self._delegation_key_expiry = datetime.min.replace(tzinfo=timezone.utc)

    def put(self, key, data, content_type, metadata=None):
        from azure.storage.blob import ContentSettings

        # Azure metadata names must be C# identifiers ("booking-id" is fine on S3, rejected here).
        names_ok = {k.replace("-", "_"): v for k, v in (metadata or {}).items()}
        # BlobClient.upload_blob returns the response headers (incl. version_id); the container's returns a client.
        result = self.client.get_blob_client(key).upload_blob(
            data, overwrite=True, metadata=names_ok, content_settings=ContentSettings(content_type=content_type)
        )
        return result.get("version_id") or "null"

    def list_versions(self, key):
        versions = [
            ObjectVersion(b.version_id, b.last_modified, b.size)
            for b in self.client.list_blobs(name_starts_with=key, include=["versions"])
            if b.name == key and b.version_id
        ]
        return sorted(versions, key=lambda v: v.last_modified, reverse=True)

    def _user_delegation_key(self):
        """One delegation key per hour, reused for every SAS signed in that hour."""
        from datetime import timedelta

        now = datetime.now(timezone.utc)
        if self._delegation_key is None or now > self._delegation_key_expiry - timedelta(minutes=10):
            self._delegation_key = self.service.get_user_delegation_key(now - timedelta(minutes=5), now + timedelta(hours=1))
            self._delegation_key_expiry = now + timedelta(hours=1)
        return self._delegation_key

    def presign(self, key, version_id=None, filename=None):
        from datetime import timedelta
        from urllib.parse import quote

        from azure.storage.blob import BlobSasPermissions, generate_blob_sas

        now = datetime.now(timezone.utc)
        version = version_id if version_id and version_id != "null" else None
        sas = generate_blob_sas(
            account_name=self.service.account_name,
            container_name=self.container,
            blob_name=key,
            user_delegation_key=self._user_delegation_key(),
            permission=BlobSasPermissions(read=True),       # read only, this one blob (or version)
            start=now - timedelta(minutes=5),                # tolerate small clock differences
            expiry=now + timedelta(seconds=settings.presign_seconds),
            version_id=version,
            content_disposition=f'attachment; filename="{filename}"' if filename else None,
        )
        url = f"{self.client.url}/{quote(key)}?{sas}"
        return url + (f"&versionid={quote(version)}" if version else "")


class LocalStorage(Storage):
    def __init__(self, base_dir: str, secret_key: str):
        self.base = Path(base_dir).resolve()
        self.base.mkdir(parents=True, exist_ok=True)
        self.signer = URLSafeTimedSerializer(secret_key, salt="lablend-local-files")

    def _dir(self, key: str) -> Path:
        path = (self.base / key).resolve()
        if self.base not in path.parents:
            raise ValueError("Invalid object key")
        return path

    def put(self, key, data, content_type, metadata=None):
        folder = self._dir(key)
        folder.mkdir(parents=True, exist_ok=True)
        version_id = f"{int(time.time() * 1000)}-{secrets.token_hex(4)}"
        (folder / version_id).write_bytes(data)
        meta = {
            "content_type": content_type,
            "metadata": metadata or {},
            "last_modified": datetime.now(timezone.utc).isoformat(),
            "size": len(data),
        }
        (folder / f"{version_id}.meta.json").write_text(json.dumps(meta))
        return version_id

    def list_versions(self, key):
        folder = self._dir(key)
        if not folder.is_dir():
            return []
        versions = []
        for meta_file in folder.glob("*.meta.json"):
            meta = json.loads(meta_file.read_text())
            version_id = meta_file.name.removesuffix(".meta.json")
            versions.append(ObjectVersion(version_id, datetime.fromisoformat(meta["last_modified"]), meta["size"]))
        return sorted(versions, key=lambda v: v.last_modified, reverse=True)

    def presign(self, key, version_id=None, filename=None):
        if version_id is None:
            latest = self.list_versions(key)
            if not latest:
                raise FileNotFoundError(key)
            version_id = latest[0].version_id
        token = self.signer.dumps({"k": key, "v": version_id, "f": filename})
        return f"/files/{token}"

    def open_signed(self, token: str) -> tuple[Path, str, str | None]:
        """Validate a link created by presign(); return (path, content_type, filename)."""
        try:
            data = self.signer.loads(token, max_age=settings.presign_seconds)
        except BadSignature as exc:  # includes SignatureExpired
            raise PermissionError("Link is invalid or has expired") from exc
        folder = self._dir(data["k"])
        path = folder / data["v"]
        meta = json.loads((folder / f"{data['v']}.meta.json").read_text())
        return path, meta["content_type"], data.get("f")


@lru_cache
def get_storage() -> Storage:
    if settings.storage_backend == "s3":
        return S3Storage(settings.s3_bucket, settings.aws_region)
    if settings.storage_backend == "azure":
        return AzureBlobStorage(settings.azure_account_url, settings.azure_container)
    return LocalStorage(settings.local_storage_dir, settings.secret_key)
