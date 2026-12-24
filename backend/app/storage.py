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


def get_storage() -> Storage:
    s = get_settings()
    if s.storage == "local":
        return LocalStorage(Path(s.media_dir))
    raise NotImplementedError(f"storage '{s.storage}' not wired yet")
