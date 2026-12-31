"""The signed-in customer: profile, cars, points and tier, account deletion."""
from typing import Literal

from fastapi import Query, APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import (
    AuthSession, Car, Company, Order, PointsEntry, PushToken, Reward, ServiceDef, SupportMessage, TopupRequest, User,
    VehicleBrand, VehicleGeneration, VehicleModel,
    WalletEntry, WithdrawRequest, utcnow,
)
from ..security import Principal, require_customer
from ..services import (
    annual_spend, car_fit, car_owner_ok, car_summary, maintenance_summary, next_expiry, no_shows, point_value, points_balance, rates,
    lock_wallet, withdrawal_quote, mask_contacts, tier_for, topup_bonus_rate, wallet_balance, wallet_owner, wallet_parts, withdrawable,
)

router = APIRouter(prefix="/me", tags=["me"])

ACTIVE = ("pending_confirm", "confirmed", "in_progress")


class ProfileIn(BaseModel):
    name: str = Field(max_length=80)


class CarIn(BaseModel):
    plate: str = Field(default="", max_length=20)
    brand_id: int | None = None
    model_id: int | None = None
    generation_id: int | None = None
    # "سيارتي مو موجودة": what they type when their make or model isn't in the list
    custom_make: str = Field(default="", max_length=40)
    custom_model: str = Field(default="", max_length=40)
    year: int = Field(ge=1970, le=2035)
    cylinders: int = Field(ge=0, le=16)  # 0 = electric
    fuel: Literal["petrol", "diesel", "hybrid", "electric"]
    color: str = Field(default="", max_length=30)
    is_default: bool = False


def _user(db: Session, p: Principal) -> User:
    return db.get(User, p.id)


def _my_cars_q(db: Session, p: Principal):
    """Fleet members share their company's cars; everyone else has their own."""
    u = db.get(User, p.id)
    return select(Car).where(Car.company_id == u.company_id) if u.company_id else \
        select(Car).where(Car.user_id == p.id, Car.company_id.is_(None))


@router.get("")
def me(p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    u = _user(db, p)
    spend = annual_spend(db, u.id)
    suspended = u.suspended_until if u.suspended_until and u.suspended_until > utcnow() else None
    return {"id": u.id, "name": u.name, "phone": u.phone, "points": points_balance(db, u.id),
            "suspended_until": suspended and suspended.isoformat(), "no_shows": no_shows(db, u.id),
            "company": _company_brief(db, u), "company_invite": _invite_brief(db, u), "wallet": wallet_balance(db, *wallet_owner(db, u.id)),
            "annual_spend": spend, **tier_for(spend),
            "has_car": db.scalar(_my_cars_q(db, p).limit(1)) is not None}  # a driver has the company's cars


def _company_brief(db: Session, u: User) -> dict | None:
    if not u.company_id:
        return None
    c = db.get(Company, u.company_id)
    return {"id": c.id, "name": c.name, "role": u.company_role, "billing": c.billing}


# ---------- joining and leaving a company ----------
def _invite_brief(db: Session, u: User) -> dict | None:
    c = u.company_invite_id and db.get(Company, u.company_invite_id)
    return {"company": c.name, "role": u.company_invite_role} if c else None


@router.post("/company-invite/{answer}")
def answer_invite(answer: Literal["accept", "reject"], p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    """A company's manager can only ask. Joining switches the app to the company's cars and wallet, so it's their choice;
    their own cars, wallet and points stay theirs and come back when they leave."""
    u = _user(db, p)
    if not u.company_invite_id:
        raise HTTPException(404, "ما فيه دعوة تنتظر")
    if answer == "accept":
        u.company_id, u.company_role = u.company_invite_id, u.company_invite_role or "member"
    u.company_invite_id, u.company_invite_role = None, ""
    db.commit()
    return {"ok": True}


def _sole_manager(db: Session, u: User) -> bool:
    return u.company_role == "manager" and not db.scalar(select(User.id).where(
        User.company_id == u.company_id, User.company_role == "manager", User.id != u.id, User.deleted_at.is_(None)).limit(1))


@router.post("/company/leave")
def leave_company(p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    u = _user(db, p)
    if not u.company_id:
        raise HTTPException(404, "حسابك مو مربوط بشركة")
    if _sole_manager(db, u):
        raise HTTPException(409, "أنت المسؤول الوحيد. عيّن مسؤول ثاني أول")
    u.company_id, u.company_role = None, ""
    db.commit()
    return {"ok": True}


@router.get("/maintenance")
def my_maintenance(p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    """صياناتي: what each car cost, by system, and the history."""
    return maintenance_summary(db, db.scalars(_my_cars_q(db, p)).all())


@router.get("/wallet")
def my_wallet(p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    otype, oid = wallet_owner(db, p.id)
    entries = db.scalars(select(WalletEntry).where(WalletEntry.owner_type == otype, WalletEntry.owner_id == oid)
                         .order_by(WalletEntry.id.desc()).limit(50))
    pending = db.scalars(select(TopupRequest).where(TopupRequest.owner_type == otype, TopupRequest.owner_id == oid,
                                                    TopupRequest.status == "pending"))
    cash, gift = wallet_parts(db, otype, oid)
    r = rates(db)
    wd = db.scalar(select(WithdrawRequest).where(WithdrawRequest.owner_type == otype, WithdrawRequest.owner_id == oid,
                                                WithdrawRequest.status == "pending"))
    return {"balance": round(cash + gift, 2), "cash": cash, "gift": gift, "owner": otype,
            "withdrawable": withdrawable(db, otype, oid),
            "bonus": {"base": r["wallet_bonus_company"] if otype == "company" else r["wallet_bonus"],
                      "transfer": r["wallet_bonus_transfer"], "min": r["topup_bonus_min"]},
            "entries": [{"amount": e.amount, "kind": e.kind, "bucket": e.bucket, "note": e.note, "order_id": e.order_id,
                         "at": e.created_at.isoformat()} for e in entries],
            "pending_withdrawal": {"id": wd.id, "amount": wd.amount} if wd else None,
            "pending_topups": [{"id": t.id, "amount": t.amount, "method": t.method, "at": t.created_at.isoformat()}
                               for t in pending],
            "note": "رصيدك قسمين: الكاش اللي شحنته تقدر تسحبه، وهدية ترباس تنصرف على الطلبات بس وتنصرف آخر شي. "
                    "لو سحبت، تنشال هدية المبلغ المسحوب بس، وهدية اللي صرفته تبقى لك للطلبات."}


class WithdrawIn(BaseModel):
    amount: float = Field(ge=0.01, le=10_000_000)


@router.get("/wallet/withdraw-quote")
def withdraw_quote(amount: float = Query(gt=0, le=10_000_000), p: Principal = Depends(require_customer),
                   db: Session = Depends(get_db)):
    """What a withdrawal of this amount would take off the gift, before they ask for it."""
    otype, oid = wallet_owner(db, p.id)
    q = withdrawal_quote(db, otype, oid, round(amount, 2))
    return {"ok": q["ok"], "gift_lost": q["forfeit"], "clawback": q["clawback"], "gift_left": q["gift_after"],
            "withdrawable": withdrawable(db, otype, oid)}


@router.post("/wallet/withdraw-request", status_code=201)
def withdraw_request(body: WithdrawIn, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    otype, oid = wallet_owner(db, p.id)
    if otype == "company" and _user(db, p).company_role != "manager":
        raise HTTPException(403, "السحب من محفظة الشركة لمسؤول الشركة")
    lock_wallet(db, otype, oid)
    if db.scalar(select(WithdrawRequest).where(WithdrawRequest.owner_type == otype, WithdrawRequest.owner_id == oid,
                                               WithdrawRequest.status == "pending")):
        raise HTTPException(409, "عندك طلب سحب ينتظر")
    amount = round(body.amount, 2)
    q = withdrawal_quote(db, otype, oid, amount)
    if not q["ok"]:
        can = withdrawable(db, otype, oid)
        raise HTTPException(422, f"تقدر تسحب لين {can} ريال. الهدية ما تنسحب، واللي صرفته من الهدية فوق نصيبك ينخصم من الكاش")
    w = WithdrawRequest(owner_type=otype, owner_id=oid, amount=amount, clawback=q["clawback"], gift_forfeited=q["forfeit"])
    db.add(w)
    db.flush()
    # held right away, so it can't be spent while the money is on its way back
    db.add(WalletEntry(owner_type=otype, owner_id=oid, amount=-amount, kind="withdraw", ref_id=w.id, note="سحب قيد المراجعة"))
    if q["clawback"] > 0:
        db.add(WalletEntry(owner_type=otype, owner_id=oid, amount=-q["clawback"], kind="clawback", ref_id=w.id,
                           note="هدية صرفتها فوق نصيبك"))
    if q["forfeit"] > 0:
        db.add(WalletEntry(owner_type=otype, owner_id=oid, amount=-q["forfeit"], kind="forfeit", bucket="gift", ref_id=w.id,
                           note="هدية المبلغ المسحوب"))
    db.commit()
    return {"id": w.id, "gift_lost": q["forfeit"], "clawback": q["clawback"], "gift_left": q["gift_after"],
            "how": "بنرجع المبلغ لنفس الحساب اللي حولت منه"
                   + (f"، وتنشال هدية المبلغ المسحوب ({q['forfeit']} ريال)" if q["forfeit"] > 0 else "")
                   + (f"، وانخصم {q['clawback']} ريال مقابل هدية صرفتها فوق نصيبك" if q["clawback"] > 0 else "")
                   + (f". باقي لك {q['gift_after']} ريال هدية للطلبات" if q["gift_after"] > 0 else "") + "."}


class TopupIn(BaseModel):
    amount: float = Field(ge=50, le=500_000)
    method: Literal["transfer", "sadad", "mada", "apple_pay", "stc_pay"] = "transfer"


@router.post("/wallet/topup-request", status_code=201)
def topup_request(body: TopupIn, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    otype, oid = wallet_owner(db, p.id)
    if otype == "company" and _user(db, p).company_role != "manager":
        raise HTTPException(403, "شحن محفظة الشركة لمسؤول الشركة")
    if body.method in ("mada", "apple_pay", "stc_pay") and get_settings().payment_provider == "fake":
        raise HTTPException(409, "الشحن بمدى وApple Pay وSTC Pay يتفعّل بعد ربط مزود الدفع")
    if db.scalar(select(func.count()).select_from(TopupRequest).where(
            TopupRequest.owner_type == otype, TopupRequest.owner_id == oid, TopupRequest.status == "pending")) >= 3:
        raise HTTPException(429, "عندك طلبات شحن تنتظر")
    t = TopupRequest(owner_type=otype, owner_id=oid, amount=round(body.amount, 2), method=body.method)
    db.add(t)
    db.commit()
    bonus = topup_bonus_rate(db, otype, body.method, body.amount)
    how = ("بنصدر لك فاتورة سداد بالمبلغ تدفعها من تطبيق بنكك، وأول ما تندفع ينضاف الرصيد." if body.method == "sadad"
           else "حوّل المبلغ لحساب ترباس البنكي، وأول ما يوصل ينضاف الرصيد.")
    return {"id": t.id, "method": body.method, "bonus_rate": bonus, "bonus": round(body.amount * bonus, 2), "how": how}


@router.patch("")
def update_me(body: ProfileIn, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    u = _user(db, p)
    u.name = mask_contacts(body.name.strip(), 80)  # the workshop sees the first name
    db.commit()
    return {"ok": True}


def _car_out(c: Car, db: Session | None = None) -> dict:
    return {"label": car_summary(db, c) if db else "", "plate": c.plate, "company": bool(c.company_id), "id": c.id, "brand_id": c.brand_id, "model_id": c.model_id, "generation_id": c.generation_id,
            "listed": bool(c.model_id), "fit": car_fit(db, c) if db else None,
            "year": c.year, "cylinders": c.cylinders, "fuel": c.fuel, "color": c.color, "is_default": c.is_default}


@router.get("/cars")
def my_cars(p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    return [_car_out(c, db) for c in db.scalars(_my_cars_q(db, p)
                                            .order_by(Car.is_default.desc(), Car.id))]


@router.post("/cars", status_code=201)
def add_car(body: CarIn, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    if body.model_id is None:  # not in our list: they type it, and it waits for the admin to add it
        if body.brand_id is not None and not db.get(VehicleBrand, body.brand_id):
            raise HTTPException(422, "الماركة غير موجودة")
        if body.brand_id is None and len(body.custom_make.strip()) < 2:
            raise HTTPException(422, "اكتب ماركة سيارتك")
        if len(body.custom_model.strip()) < 1:
            raise HTTPException(422, "اكتب موديل سيارتك")
        body.generation_id = None
        body.custom_make = mask_contacts(body.custom_make.strip(), 40) if body.brand_id is None else ""
        body.custom_model = mask_contacts(body.custom_model.strip(), 40)
    else:
        m = db.get(VehicleModel, body.model_id)
        if not m or m.brand_id != body.brand_id:
            raise HTTPException(422, "الموديل لا يتبع الماركة")
        body.custom_make = body.custom_model = ""
    if body.generation_id:
        g = db.get(VehicleGeneration, body.generation_id)
        if not g or g.model_id != body.model_id or not (g.year_from <= body.year <= g.year_to):
            raise HTTPException(422, "الجيل لا يطابق الموديل أو السنة")
    u = _user(db, p)
    first = db.scalar(_my_cars_q(db, p).limit(1)) is None
    if body.is_default or first:
        for c in db.scalars(_my_cars_q(db, p)):
            c.is_default = False
    car = Car(user_id=p.id, company_id=u.company_id, **body.model_dump(exclude={"is_default"}),
              is_default=body.is_default or first)
    db.add(car)
    db.commit()
    return _car_out(car, db)


@router.post("/cars/{car_id}/default")
def make_default(car_id: int, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    """The car the app shows prices for unless the customer picks another one."""
    car = db.get(Car, car_id)
    if not car_owner_ok(db, car, p.id):
        raise HTTPException(404, "السيارة غير موجودة")
    for c in db.scalars(_my_cars_q(db, p)):
        c.is_default = False
    car.is_default = True
    db.commit()
    return _car_out(car, db)


class CarBatteryIn(BaseModel):
    battery_ah: int | None = Field(default=None, ge=20, le=250)


@router.put("/cars/{car_id}/battery")
def set_car_battery(car_id: int, body: CarBatteryIn, p: Principal = Depends(require_customer),
                    db: Session = Depends(get_db)):
    """The amps written on the car's own battery, for "المناسب لسيارتي" in batteries."""
    car = db.get(Car, car_id)
    if not car_owner_ok(db, car, p.id):
        raise HTTPException(404, "السيارة غير موجودة")
    car.battery_ah = body.battery_ah
    db.commit()
    return {"ok": True, "fit": car_fit(db, car)}


@router.delete("/cars/{car_id}")
def delete_car(car_id: int, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    car = db.get(Car, car_id)
    if not car_owner_ok(db, car, p.id):
        raise HTTPException(404, "السيارة غير موجودة")
    if car.company_id and _user(db, p).company_role != "manager":
        raise HTTPException(403, "حذف سيارات الشركة لمسؤول الشركة")
    db.execute(update(Order).where(Order.car_id == car_id).values(car_id=None))
    was_default = car.is_default
    db.delete(car)
    db.flush()
    if was_default:
        nxt = db.scalar(_my_cars_q(db, p).order_by(Car.id))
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
    if not car_owner_ok(db, car, p.id):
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
    u = _user(db, p)
    if u.company_id and _sole_manager(db, u):
        raise HTTPException(409, "أنت المسؤول الوحيد بالشركة. عيّن مسؤول ثاني قبل حذف الحساب")
    # their own money never disappears with the account
    lock_wallet(db, "user", p.id)
    waiting = [db.scalar(select(m.id).where(m.owner_type == "user", m.owner_id == p.id, m.status == "pending").limit(1))
               for m in (WithdrawRequest, TopupRequest)]
    if any(waiting):
        raise HTTPException(409, "عندك شحن أو سحب ما انتهى بالمحفظة. احذف الحساب بعد ما يخلص")
    if withdrawable(db, "user", p.id) > 0:
        raise HTTPException(409, f"عندك {withdrawable(db, 'user', p.id)} ريال كاش بمحفظتك. اسحبها أول وبعدها احذف الحساب")
    # what stays for accounting has no address or words of theirs in it
    db.execute(update(Order).where(Order.user_id == p.id).values(delivery_address="", tow_address="", customer_note=""))
    own_cars = select(Car.id).where(Car.user_id == p.id, Car.company_id.is_(None))
    db.execute(update(Order).where(Order.car_id.in_(own_cars)).values(car_id=None).execution_options(synchronize_session=False))
    db.execute(delete(PushToken).where(PushToken.role == "customer", PushToken.subject_id == p.id))
    db.execute(delete(SupportMessage).where(SupportMessage.role == "customer", SupportMessage.subject_id == p.id))
    db.execute(delete(Car).where(Car.user_id == p.id, Car.company_id.is_(None)))
    db.execute(update(AuthSession).where(AuthSession.role == "customer", AuthSession.subject_id == p.id)
               .values(revoked=True))
    u.phone, u.name, u.deleted_at = None, "", utcnow()
    u.company_id, u.company_role, u.company_invite_id, u.company_invite_role = None, "", None, ""
    db.commit()
    return {"ok": True}
