"""Product images behind one interface. Local disk for dev; an S3-compatible bucket (e.g. Cloudflare R2) in prod."""
import secrets
from pathlib import Path
from typing import Protocol

from .config import get_settings

MAX_BYTES = 2 * 1024 * 1024
_MAGIC = {b"\xff\xd8\xff": "jpg", b"\x89PNG\r\n\x1a\n": "png", b"RIFF": "webp"}


def sniff(data: bytes) -> str | None:
    for magic, ext in _MAGIC.items():
        if data.startswith(magic):
            if ext == "webp" and data[8:12] != b"WEBP":
                return None
            return ext
    return None


class Storage(Protocol):
    def put(self, data: bytes, ext: str) -> str: ...
    def url(self, key: str) -> str: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def put(self, data: bytes, ext: str) -> str:
        key = f"{secrets.token_hex(16)}.{ext}"
        (self.root / key).write_bytes(data)
        return key

    def url(self, key: str) -> str:
        return f"/media/{key}"


class S3Storage:
    """Any S3-compatible bucket (AWS S3, Cloudflare R2). Objects are public-read by key; keys are random."""

    def __init__(self, bucket: str, endpoint: str, key_id: str, secret: str, public_base: str):
        import boto3
        if not all((bucket, key_id, secret, public_base)):
            raise RuntimeError("TERBAS_S3_* settings are incomplete")
        self.bucket, self.public_base = bucket, public_base.rstrip("/")
        self.client = boto3.client("s3", endpoint_url=endpoint or None, aws_access_key_id=key_id,
                                   aws_secret_access_key=secret)

    def put(self, data: bytes, ext: str) -> str:
        key = f"p/{secrets.token_hex(16)}.{ext}"
        ctype = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[ext]
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=ctype,
                               CacheControl="public, max-age=31536000, immutable")
        return key

    def url(self, key: str) -> str:
        return f"{self.public_base}/{key}"


def get_storage() -> Storage:
    s = get_settings()
    if s.storage == "local":
        return LocalStorage(Path(s.media_dir))
    if s.storage == "s3":
        return S3Storage(s.s3_bucket, s.s3_endpoint, s.s3_key_id, s.s3_secret, s.s3_public_base)
    raise NotImplementedError(f"storage '{s.storage}' not wired yet")
