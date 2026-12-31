"""Phone normalization, OTP hashing, session tokens and auth dependencies."""
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import AuthSession, Partner, User, utcnow

_SA_MOBILE = re.compile(r"^(?:\+?966|0)?(5\d{8})$")


def normalize_phone(raw: str) -> str:
    """Return a Saudi mobile as +9665XXXXXXXX, or raise ValueError."""
    digits = re.sub(r"[\s\-()]", "", raw or "")
    digits = digits.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    if digits.startswith("00966"):
        digits = digits[2:]
    m = _SA_MOBILE.match(digits)
    if not m:
        raise ValueError("رقم جوال سعودي غير صحيح")
    return "+966" + m.group(1)


def _hmac(value: str) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def new_otp_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(phone: str, purpose: str, code: str) -> str:
    return _hmac(f"otp:{purpose}:{phone}:{code}")


def otp_matches(stored_hash: str, phone: str, purpose: str, code: str) -> bool:
    return hmac.compare_digest(stored_hash, hash_otp(phone, purpose, code))


def hash_token(token: str) -> str:
    return _hmac(f"session:{token}")


def issue_session(db: Session, role: str, subject_id: int) -> str:
    s = get_settings()
    token = secrets.token_urlsafe(32)
    lasts = timedelta(hours=s.admin_session_hours) if role == "admin" else timedelta(days=s.session_ttl_days)
    db.add(AuthSession(token_hash=hash_token(token), role=role, subject_id=subject_id, expires_at=utcnow() + lasts))
    return token


def client_ip(request: Request) -> str:
    """The caller's address for rate limits. X-Forwarded-For is read from the right: only what our own host added there
    can be trusted, the rest is whatever the caller typed."""
    s = get_settings()
    peer = request.client.host if request.client else ""
    if s.client_ip_header:
        return (request.headers.get(s.client_ip_header) or peer).strip()[:45]
    if s.trusted_proxies > 0:
        hops = [h.strip() for h in ",".join(request.headers.getlist("x-forwarded-for")).split(",") if h.strip()]
        if len(hops) >= s.trusted_proxies:
            return hops[-s.trusted_proxies][:45]
    return peer


@dataclass
class Principal:
    role: str  # customer | partner | admin
    id: int
    session_id: int


def _bearer(request: Request) -> str | None:
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return None


def current_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    token = _bearer(request)
    if not token:
        raise HTTPException(401, "يلزم تسجيل الدخول")
    row = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    if not row or row.revoked or row.expires_at < utcnow():
        raise HTTPException(401, "انتهت الجلسة، سجل دخول من جديد")
    # the subject must still exist and be active
    if row.role in ("customer", "admin"):
        u = db.get(User, row.subject_id)
        if not u or u.deleted_at is not None or (row.role == "admin" and not u.is_admin):
            raise HTTPException(401, "الحساب غير متاح")
    elif row.role == "partner":
        p = db.get(Partner, row.subject_id)
        if not p or not p.active:
            raise HTTPException(401, "الحساب غير متاح")
    return Principal(role=row.role, id=row.subject_id, session_id=row.id)


def require(*roles: str):
    def dep(p: Principal = Depends(current_principal)) -> Principal:
        if p.role not in roles:
            raise HTTPException(403, "غير مصرح")
        return p
    return dep


require_customer = require("customer")
require_partner = require("partner")
require_admin = require("admin")
