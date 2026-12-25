"""Technical support: each customer or partner has one conversation with the Terbas team."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Partner, SupportMessage, User, utcnow
from ..security import Principal, current_principal, require_admin

router = APIRouter(tags=["support"])


class SupportIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


def _out(m: SupportMessage) -> dict:
    return {"id": m.id, "from": "support" if m.from_admin else "me", "body": m.body, "at": m.created_at.isoformat()}


WELCOME = "هلا فيك بالدعم الفني لترباس. اكتب مشكلتك أو سؤالك ونرد عليك بأقرب وقت."


@router.get("/support")
def my_support(p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    if p.role not in ("customer", "partner"):
        raise HTTPException(403, "غير مصرح")
    rows = db.scalars(select(SupportMessage).where(SupportMessage.role == p.role, SupportMessage.subject_id == p.id)
                      .order_by(SupportMessage.id)).all()
    return {"welcome": WELCOME, "messages": [_out(m) for m in rows]}


@router.post("/support", status_code=201)
def send_support(body: SupportIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    if p.role not in ("customer", "partner"):
        raise HTTPException(403, "غير مصرح")
    recent = db.scalar(select(func.count()).select_from(SupportMessage).where(
        SupportMessage.role == p.role, SupportMessage.subject_id == p.id, SupportMessage.from_admin.is_(False),
        SupportMessage.created_at >= utcnow() - timedelta(hours=1)))
    if recent >= 30:
        raise HTTPException(429, "أرسلت رسائل كثير، انتظر رد الدعم")
    m = SupportMessage(role=p.role, subject_id=p.id, body=body.body.strip())
    db.add(m)
    db.commit()
    return _out(m)


# ---------- admin side ----------
@router.get("/admin/support", dependencies=[Depends(require_admin)])
def support_threads(db: Session = Depends(get_db)):
    last_ids = db.execute(select(SupportMessage.role, SupportMessage.subject_id, func.max(SupportMessage.id))
                          .group_by(SupportMessage.role, SupportMessage.subject_id)).all()
    out = []
    for role, sid, mid in last_ids:
        m = db.get(SupportMessage, mid)
        if role == "customer":
            u = db.get(User, sid)
            who = f"عميل: {(u.name if u and u.name else 'بدون اسم')} ({u.phone if u and u.phone else 'محذوف'})"
        else:
            pt = db.get(Partner, sid)
            who = f"شريك: {pt.legal_name if pt else sid} ({pt.code if pt else ''})"
        out.append({"role": role, "subject_id": sid, "who": who, "last": m.body, "waiting": not m.from_admin,
                    "at": m.created_at.isoformat()})
    out.sort(key=lambda r: (r["waiting"], r["at"]), reverse=True)
    return out


@router.get("/admin/support/{role}/{subject_id}", dependencies=[Depends(require_admin)])
def support_thread(role: str, subject_id: int, db: Session = Depends(get_db)):
    rows = db.scalars(select(SupportMessage).where(SupportMessage.role == role, SupportMessage.subject_id == subject_id)
                      .order_by(SupportMessage.id)).all()
    return [{"id": m.id, "from": "support" if m.from_admin else role, "body": m.body, "at": m.created_at.isoformat()}
            for m in rows]


@router.post("/admin/support/{role}/{subject_id}", status_code=201, dependencies=[Depends(require_admin)])
def support_reply(role: str, subject_id: int, body: SupportIn, db: Session = Depends(get_db)):
    if role not in ("customer", "partner"):
        raise HTTPException(422, "نوع غير صحيح")
    if not db.scalar(select(SupportMessage.id).where(SupportMessage.role == role, SupportMessage.subject_id == subject_id)):
        raise HTTPException(404, "ما فيه محادثة")
    m = SupportMessage(role=role, subject_id=subject_id, from_admin=True, body=body.body.strip())
    db.add(m)
    db.commit()
    return {"id": m.id}
