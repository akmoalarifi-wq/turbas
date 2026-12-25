"""The signed-in customer: profile, cars, points and tier, account deletion."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import (
    AuthSession, Car, Order, PointsEntry, Reward, ServiceDef, User, VehicleGeneration, VehicleModel, utcnow,
)
from ..security import Principal, require_customer
from ..services import annual_spend, car_summary, next_expiry, no_shows, point_value, points_balance, tier_for

router = APIRouter(prefix="/me", tags=["me"])

ACTIVE = ("pending_confirm", "confirmed", "in_progress")


class ProfileIn(BaseModel):
    name: str = Field(max_length=80)


class CarIn(BaseModel):
    brand_id: int
    model_id: int
    generation_id: int | None = None
    year: int = Field(ge=1970, le=2035)
    cylinders: int = Field(ge=0, le=16)  # 0 = electric
    fuel: Literal["petrol", "diesel", "hybrid", "electric"]
    color: str = Field(default="", max_length=30)
    is_default: bool = False


def _user(db: Session, p: Principal) -> User:
    return db.get(User, p.id)


@router.get("")
def me(p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    u = _user(db, p)
    spend = annual_spend(db, u.id)
    suspended = u.suspended_until if u.suspended_until and u.suspended_until > utcnow() else None
    return {"id": u.id, "name": u.name, "phone": u.phone, "points": points_balance(db, u.id),
            "suspended_until": suspended and suspended.isoformat(), "no_shows": no_shows(db, u.id),
            "annual_spend": spend, **tier_for(spend),
            "has_car": db.scalar(select(Car.id).where(Car.user_id == u.id)) is not None}


@router.patch("")
def update_me(body: ProfileIn, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    u = _user(db, p)
    u.name = body.name.strip()
    db.commit()
    return {"ok": True}


def _car_out(c: Car, db: Session | None = None) -> dict:
    return {"label": car_summary(db, c) if db else "", "id": c.id, "brand_id": c.brand_id, "model_id": c.model_id, "generation_id": c.generation_id,
            "year": c.year, "cylinders": c.cylinders, "fuel": c.fuel, "color": c.color, "is_default": c.is_default}


@router.get("/cars")
def my_cars(p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    return [_car_out(c, db) for c in db.scalars(select(Car).where(Car.user_id == p.id)
                                            .order_by(Car.is_default.desc(), Car.id))]


@router.post("/cars", status_code=201)
def add_car(body: CarIn, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    m = db.get(VehicleModel, body.model_id)
    if not m or m.brand_id != body.brand_id:
        raise HTTPException(422, "الموديل لا يتبع الماركة")
    if body.generation_id:
        g = db.get(VehicleGeneration, body.generation_id)
        if not g or g.model_id != body.model_id or not (g.year_from <= body.year <= g.year_to):
            raise HTTPException(422, "الجيل لا يطابق الموديل أو السنة")
    first = db.scalar(select(Car.id).where(Car.user_id == p.id)) is None
    if body.is_default or first:
        db.execute(update(Car).where(Car.user_id == p.id).values(is_default=False))
    car = Car(user_id=p.id, **body.model_dump(exclude={"is_default"}), is_default=body.is_default or first)
    db.add(car)
    db.commit()
    return _car_out(car, db)


@router.post("/cars/{car_id}/default")
def make_default(car_id: int, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    """The car the app shows prices for unless the customer picks another one."""
    car = db.get(Car, car_id)
    if not car or car.user_id != p.id:
        raise HTTPException(404, "السيارة غير موجودة")
    db.execute(update(Car).where(Car.user_id == p.id).values(is_default=False))
    car.is_default = True
    db.commit()
    return _car_out(car, db)


@router.delete("/cars/{car_id}")
def delete_car(car_id: int, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    car = db.get(Car, car_id)
    if not car or car.user_id != p.id:
        raise HTTPException(404, "السيارة غير موجودة")
    db.execute(update(Order).where(Order.car_id == car_id).values(car_id=None))
    was_default = car.is_default
    db.delete(car)
    db.flush()
    if was_default:
        nxt = db.scalar(select(Car).where(Car.user_id == p.id).order_by(Car.id))
        if nxt:
            nxt.is_default = True
    db.commit()
    return {"ok": True}


@router.get("/points")
def my_points(p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    log = db.scalars(select(PointsEntry).where(PointsEntry.user_id == p.id)
                     .order_by(PointsEntry.id.desc()).limit(50))
    spend = annual_spend(db, p.id)
    s = get_settings()
    return {"balance": points_balance(db, p.id), "next_expiry": next_expiry(db, p.id),
            "earn_rules": "نقطة عن كل ريال بالورش، ونقطة عن كل 2.5 ريال بالقطع والكفرات والبطاريات والزيوت",
            "expire_days": s.points_expire_days,
            **tier_for(spend), "annual_spend": spend,
            "log": [{"points": e.points, "reason": e.reason, "order_id": e.order_id,
                     "at": e.created_at.isoformat()} for e in log]}


@router.get("/rewards")
def my_rewards(car_id: int, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    """Rewards priced for this car's brand (brand-specific price wins over the default)."""
    car = db.get(Car, car_id)
    if not car or car.user_id != p.id:
        raise HTTPException(404, "السيارة غير موجودة")
    rows = db.execute(select(Reward, ServiceDef).join(ServiceDef, ServiceDef.id == Reward.service_def_id)
                      .where(Reward.active.is_(True),
                             (Reward.brand_id.is_(None)) | (Reward.brand_id == car.brand_id))).all()
    best: dict[int, tuple] = {}
    for r, s in rows:
        if s.id not in best or r.brand_id is not None:
            best[s.id] = (r, s)
    bal = points_balance(db, p.id)
    # the real cost depends on the workshop's labor price: max(points_cost, ceil(labor * points_per_sar))
    per_sar = get_settings().redemption_platform_share / point_value()
    from .. import catalog_data as D
    out = [{"reward_id": r.id, "service_def_id": s.id, "service_name": s.name, "points_cost": r.points_cost,
            "points_per_sar": round(per_sar, 4), "balance": bal, "affordable": bal >= r.points_cost,
            "easy": s.name in D.EASY_REWARDS} for r, s in best.values()]
    out.sort(key=lambda x: (not x["easy"], x["service_name"]))
    return out


@router.delete("")
def delete_account(p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    """In-app account deletion (App Store rule + PDPL). Orders stay for accounting, without personal data."""
    if db.scalar(select(Order.id).where(Order.user_id == p.id, Order.status.in_(ACTIVE))):
        raise HTTPException(409, "عندك طلب مفتوح، أنهه أو ألغه قبل حذف الحساب")
    db.execute(update(Order).where(Order.user_id == p.id).values(car_id=None))
    db.execute(delete(Car).where(Car.user_id == p.id))
    db.execute(update(AuthSession).where(AuthSession.role == "customer", AuthSession.subject_id == p.id)
               .values(revoked=True))
    u = _user(db, p)
    u.phone, u.name, u.deleted_at = None, "", utcnow()
    db.commit()
    return {"ok": True}
