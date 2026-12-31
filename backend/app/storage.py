"""Product images behind one interface. Local disk for dev; an S3-compatible bucket (e.g. Cloudflare R2) in prod."""
import secrets
import struct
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


def prepare_image(data: bytes) -> tuple[bytes, str | None]:
    """The picture without what the phone writes inside it (GPS location, device, comments): a shop's location is only for
    customers whose order it accepted. The picture itself and which way up it is stay the same. (data, None) if it isn't one."""
    ext = sniff(data)
    if not ext:
        return data, None
    try:
        return {"jpg": _clean_jpeg, "png": _clean_png, "webp": _clean_webp}[ext](data), ext
    except (IndexError, struct.error):
        return data, None  # cut off or broken


def _orientation(tiff: bytes) -> int:
    e = ">" if tiff[:2] == b"MM" else "<"
    at = struct.unpack(e + "I", tiff[4:8])[0]
    for i in range(struct.unpack(e + "H", tiff[at:at + 2])[0]):
        tag, _, _, val = struct.unpack(e + "HHIH", tiff[at + 2 + 12 * i:at + 12 + 12 * i])
        if tag == 0x0112:
            return val if 1 <= val <= 8 else 1
    return 1


def _clean_jpeg(d: bytes) -> bytes:
    kept, turn, i, n = [], 1, 2, len(d)
    while True:
        while d[i] != 0xFF:  # only stray bytes between segments
            i += 1
        while d[i] == 0xFF:
            i += 1
        m = d[i]
        i += 1
        if m == 0xD9:  # the end; phones can add a second picture with its own location after it
            break
        if m == 0x01 or 0xD0 <= m <= 0xD8:
            continue
        size = struct.unpack(">H", d[i:i + 2])[0]
        seg = d[i + 2:i + size]
        if size < 2 or i + size > n:
            raise IndexError
        i += size
        if m == 0xE1 and seg.startswith(b"Exif\x00\x00"):
            try:
                turn = _orientation(seg[6:])
            except struct.error:
                pass
        # keep only what the picture needs: not APP1.. (location, device), nor comments, nor the index of extra pictures
        if not (0xE1 <= m <= 0xEF or m == 0xFE) or m == 0xEE or (m == 0xE2 and seg.startswith(b"ICC_PROFILE")):
            kept.append(b"\xff" + bytes([m]) + struct.pack(">H", size) + seg)
        if m == 0xDA:  # the picture data runs until the next real marker
            j = i
            while True:
                j = d.find(b"\xff", j)
                if j < 0 or j + 1 >= n:
                    return _jpeg(kept + [d[i:n]], turn)  # no end mark
                if d[j + 1] == 0 or 0xD0 <= d[j + 1] <= 0xD7:
                    j += 2
                elif d[j + 1] == 0xFF:
                    j += 1
                else:
                    break
            kept.append(d[i:j])
            i = j
    return _jpeg(kept, turn)


def _jpeg(kept: list[bytes], turn: int) -> bytes:
    exif = b"" if turn == 1 else b"\xff\xe1\x00\x22Exif\x00\x00MM\x00\x2a\x00\x00\x00\x08\x00\x01" + \
        b"\x01\x12\x00\x03\x00\x00\x00\x01\x00" + bytes([turn]) + b"\x00\x00\x00\x00\x00\x00"
    at = 1 if kept and kept[0][1] == 0xE0 else 0
    return b"\xff\xd8" + b"".join(kept[:at]) + exif + b"".join(kept[at:]) + b"\xff\xd9"


def _clean_png(d: bytes) -> bytes:
    out, i = [d[:8]], 8
    while i + 12 <= len(d):
        size, kind = struct.unpack(">I4s", d[i:i + 8])
        if kind not in (b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"tIME"):
            out.append(d[i:i + 12 + size])
        i += 12 + size
        if kind == b"IEND":
            break
    return b"".join(out)


def _clean_webp(d: bytes) -> bytes:
    out, i = [], 12
    while i + 8 <= len(d):
        kind, size = struct.unpack("<4sI", d[i:i + 8])
        end = i + 8 + size + size % 2
        chunk = d[i:end]
        if kind == b"VP8X":
            chunk = chunk[:8] + bytes([chunk[8] & ~0x0C]) + chunk[9:]  # says "no EXIF, no XMP inside"
        if kind not in (b"EXIF", b"XMP "):
            out.append(chunk)
        i = end
    body = b"WEBP" + b"".join(out)
    return b"RIFF" + struct.pack("<I", len(body)) + body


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
