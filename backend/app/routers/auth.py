from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import AuthSession, OtpChallenge, Partner, User, utcnow
from ..security import (
    Principal, current_principal, hash_otp, issue_session, new_otp_code, normalize_phone, otp_matches,
)
from ..sms import get_sms

router = APIRouter(prefix="/auth", tags=["auth"])

Role = Literal["customer", "partner", "admin"]


class OtpRequest(BaseModel):
    phone: str = Field(max_length=20)
    role: Role = "customer"


class OtpVerify(BaseModel):
    phone: str = Field(max_length=20)
    role: Role = "customer"
    code: str = Field(pattern=r"^\d{6}$")
    name: str = Field(default="", max_length=80)


def _phone(raw: str) -> str:
    try:
        return normalize_phone(raw)
    except ValueError as e:
        raise HTTPException(422, str(e))


def _account_exists(db: Session, role: str, phone: str) -> bool:
    if role == "customer":
        return True
    if role == "partner":
        return db.scalar(select(Partner.id).where(Partner.phone == phone, Partner.active.is_(True))) is not None
    return db.scalar(select(User.id).where(User.phone == phone, User.is_admin.is_(True),
                                           User.deleted_at.is_(None))) is not None


def _is_review(phone: str, role: str) -> bool:
    s = get_settings()
    if not s.review_phone or role != "customer":
        return False
    try:
        return phone == normalize_phone(s.review_phone)
    except ValueError:
        return False


@router.post("/otp/request")
def request_otp(body: OtpRequest, request: Request, db: Session = Depends(get_db)):
    s = get_settings()
    phone = _phone(body.phone)
    ip = request.client.host if request.client else ""
    hour_ago = utcnow() - timedelta(hours=1)
    by_phone = db.scalar(select(func.count()).select_from(OtpChallenge).where(
        OtpChallenge.phone == phone, OtpChallenge.created_at > hour_ago))
    by_ip = db.scalar(select(func.count()).select_from(OtpChallenge).where(
        OtpChallenge.ip == ip, OtpChallenge.created_at > hour_ago))
    total = db.scalar(select(func.count()).select_from(OtpChallenge).where(OtpChallenge.created_at > hour_ago))
    if total >= s.otp_global_per_hour:
        raise HTTPException(503, "الخدمة مشغولة، حاول بعد شوي")
    if by_phone >= s.otp_per_phone_per_hour or by_ip >= s.otp_per_ip_per_hour:
        raise HTTPException(429, "محاولات كثيرة، حاول بعد ساعة")

    if _is_review(phone, body.role):
        return {"sent": True, "expires_in": s.otp_ttl_seconds}
    # Same answer whether or not a partner/admin account exists, so numbers can't be probed.
    if _account_exists(db, body.role, phone):
        db.execute(update(OtpChallenge).where(
            OtpChallenge.phone == phone, OtpChallenge.purpose == body.role, OtpChallenge.used.is_(False),
        ).values(used=True))
        code = new_otp_code()
        db.add(OtpChallenge(phone=phone, purpose=body.role, code_hash=hash_otp(phone, body.role, code), ip=ip,
                            expires_at=utcnow() + timedelta(seconds=s.otp_ttl_seconds)))
        db.commit()
        try:
            get_sms().send(phone, f"رمز الدخول لترباس: {code}\nلا تشاركه مع أحد.")
        except RuntimeError:
            raise HTTPException(503, "ما قدرنا نرسل الرمز، حاول بعد شوي")
    else:
        db.add(OtpChallenge(phone=phone, purpose=body.role, code_hash="-", ip=ip, used=True,
                            expires_at=utcnow()))
        db.commit()
    return {"sent": True, "expires_in": s.otp_ttl_seconds}


@router.post("/otp/verify")
def verify_otp(body: OtpVerify, db: Session = Depends(get_db)):
    s = get_settings()
    phone = _phone(body.phone)
    if _is_review(phone, body.role):
        import hmac as _h
        if not _h.compare_digest(body.code, s.review_code):
            raise HTTPException(400, "الرمز غير صحيح")
        user = db.scalar(select(User).where(User.phone == phone))
        if user is None:
            user = User(phone=phone, name="App Review")
            db.add(user)
            db.flush()
        token = issue_session(db, "customer", user.id)
        db.commit()
        return {"token": token, "role": "customer", "profile": {"id": user.id, "name": user.name, "phone": user.phone}}
    ch = db.scalar(select(OtpChallenge).where(
        OtpChallenge.phone == phone, OtpChallenge.purpose == body.role, OtpChallenge.used.is_(False),
    ).order_by(OtpChallenge.id.desc()))
    if not ch or ch.expires_at < utcnow():
        raise HTTPException(400, "الرمز منتهي، اطلب رمز جديد")
    if ch.attempts >= s.otp_max_attempts:
        ch.used = True
        db.commit()
        raise HTTPException(429, "محاولات كثيرة، اطلب رمز جديد")
    if not otp_matches(ch.code_hash, phone, body.role, body.code):
        ch.attempts += 1
        db.commit()
        raise HTTPException(400, "الرمز غير صحيح")
    ch.used = True

    if body.role == "customer":
        user = db.scalar(select(User).where(User.phone == phone))
        if user is None:
            user = User(phone=phone, name=body.name.strip())
            db.add(user)
            db.flush()
        subject_id, profile = user.id, {"id": user.id, "name": user.name, "phone": user.phone}
    elif body.role == "partner":
        p = db.scalar(select(Partner).where(Partner.phone == phone, Partner.active.is_(True)))
        if not p:
            raise HTTPException(400, "الرمز غير صحيح")
        subject_id, profile = p.id, {"id": p.id, "code": p.code, "name": p.legal_name, "kind": p.kind}
    else:
        u = db.scalar(select(User).where(User.phone == phone, User.is_admin.is_(True)))
        if not u:
            raise HTTPException(400, "الرمز غير صحيح")
        subject_id, profile = u.id, {"id": u.id, "name": u.name}

    token = issue_session(db, body.role, subject_id)
    db.commit()
    return {"token": token, "role": body.role, "profile": profile}


@router.post("/logout")
def logout(p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    db.execute(update(AuthSession).where(AuthSession.id == p.session_id).values(revoked=True))
    db.commit()
    return {"ok": True}
