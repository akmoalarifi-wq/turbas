"""Admin: partners, areas, rewards, promotions, every order and chat. Admin signs in by OTP like everyone."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    Area, Message, Order, Partner, Promotion, Redemption, Report, Reward, ServiceDef, User, WarrantyReview,
)
from ..security import Principal, normalize_phone, require_admin

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])

PREFIX = {"workshop": "WR", "parts": "PR", "tires": "TY", "batteries": "BT", "oils": "OI"}


class PartnerIn(BaseModel):
    kind: Literal["workshop", "parts", "tires", "batteries", "oils"]
    legal_name: str = Field(max_length=120)
    phone: str = Field(max_length=20)
    area_id: int
    map_url: str = Field(default="", max_length=300, pattern=r"^(https://.*)?$")
    google_rating: float | None = Field(default=None, ge=1, le=5)


class AreaIn(BaseModel):
    name: str = Field(max_length=80)


class RewardIn(BaseModel):
    service_def_id: int
    brand_id: int | None = None
    points_cost: int = Field(gt=0, le=100_000)


class PromotionIn(BaseModel):
    title: str = Field(max_length=120)
    body: str = Field(default="", max_length=500)
    offer_id: int | None = None
    product_id: int | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    paid = select(Order).where(Order.status == "delivered", Order.payment_status == "paid").subquery()
    return {
        "customers": db.scalar(select(func.count()).select_from(User).where(User.deleted_at.is_(None))),
        "partners": db.scalar(select(func.count()).select_from(Partner).where(Partner.active.is_(True))),
        "orders": db.scalar(select(func.count()).select_from(Order)),
        "delivered_paid": db.scalar(select(func.count()).select_from(paid)),
        "sales": round(float(db.scalar(select(func.coalesce(func.sum(paid.c.total), 0)))), 2),
        "commission": round(float(db.scalar(select(func.coalesce(
            func.sum(paid.c.total * paid.c.commission_rate), 0)))), 2),
        "points_payouts": round(float(db.scalar(select(func.coalesce(func.sum(Redemption.platform_payout), 0)))), 2),
    }


@router.get("/partners")
def partners(db: Session = Depends(get_db)):
    return [{"id": p.id, "code": p.code, "kind": p.kind, "legal_name": p.legal_name, "phone": p.phone,
             "area_id": p.area_id, "google_rating": p.google_rating, "active": p.active}
            for p in db.scalars(select(Partner).order_by(Partner.id))]


@router.post("/partners", status_code=201)
def add_partner(body: PartnerIn, db: Session = Depends(get_db)):
    try:
        phone = normalize_phone(body.phone)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if not db.get(Area, body.area_id):
        raise HTTPException(422, "المنطقة غير موجودة")
    n = db.scalar(select(func.count()).select_from(Partner).where(Partner.kind == body.kind)) + 1
    p = Partner(kind=body.kind, code=f"{PREFIX[body.kind]}-{1000 + n}", legal_name=body.legal_name.strip(),
                phone=phone, area_id=body.area_id, map_url=body.map_url, google_rating=body.google_rating)
    db.add(p)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "الرقم مسجل لشريك ثاني")
    return {"id": p.id, "code": p.code}


@router.post("/partners/{partner_id}/active")
def set_partner_active(partner_id: int, active: bool, db: Session = Depends(get_db)):
    p = db.get(Partner, partner_id)
    if not p:
        raise HTTPException(404, "غير موجود")
    p.active = active
    db.commit()
    return {"ok": True}


@router.post("/areas", status_code=201)
def add_area(body: AreaIn, db: Session = Depends(get_db)):
    a = Area(name=body.name.strip())
    db.add(a)
    db.commit()
    return {"id": a.id}


@router.get("/rewards")
def rewards(db: Session = Depends(get_db)):
    rows = db.execute(select(Reward, ServiceDef).join(ServiceDef, ServiceDef.id == Reward.service_def_id)).all()
    return [{"id": r.id, "service_name": s.name, "brand_id": r.brand_id, "points_cost": r.points_cost,
             "active": r.active} for r, s in rows]


@router.post("/rewards", status_code=201)
def add_reward(body: RewardIn, db: Session = Depends(get_db)):
    r = Reward(**body.model_dump())
    db.add(r)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "فيه سعر لنفس الخدمة والماركة")
    return {"id": r.id}


@router.post("/promotions", status_code=201)
def add_promotion(body: PromotionIn, db: Session = Depends(get_db)):
    pr = Promotion(**body.model_dump())
    db.add(pr)
    db.commit()
    return {"id": pr.id}


@router.get("/conversations")
def conversations(db: Session = Depends(get_db)):
    """Every order that has chat messages, newest first. Read one with GET /orders/{id}/messages."""
    rows = db.execute(select(Message.order_id, func.count(), func.max(Message.created_at))
                      .group_by(Message.order_id).order_by(func.max(Message.created_at).desc()).limit(200)).all()
    return [{"order_id": oid, "messages": n, "last_at": last.isoformat()} for oid, n, last in rows]


@router.get("/warranty-reviews")
def warranty_reviews(db: Session = Depends(get_db)):
    return [{"order_id": w.order_id, "partner_id": w.partner_id, "needed_warranty": w.needed_warranty,
             "honored": w.honored, "comment": w.comment}
            for w in db.scalars(select(WarrantyReview).order_by(WarrantyReview.id.desc()).limit(200))]


@router.get("/reports")
def reports(db: Session = Depends(get_db)):
    return [{"id": r.id, "order_id": r.order_id, "from": r.reporter_role, "reason": r.reason, "status": r.status,
             "at": r.created_at.isoformat()}
            for r in db.scalars(select(Report).order_by(Report.id.desc()).limit(200))]


@router.post("/reports/{report_id}/close")
def close_report(report_id: int, db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if not r:
        raise HTTPException(404, "غير موجود")
    r.status = "closed"
    db.commit()
    return {"ok": True}
