"""Admin: partners, areas, rewards, promotions, every order and chat. Admin signs in by OTP like everyone."""
import re
import unicodedata
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import LOCK_TOPUPS, get_db, one_at_a_time
from ..models import (
    Area, CancelRequest, Company, Message, Order, Partner, Promotion, RateSetting, Report, Reward, ServiceDef, TopupRequest,
    User, WalletEntry, WarrantyReview, Objection, PartnerSettlement, GenuineInvoice, PartnerPenalty, Product,
    TowDriver, Car, VehicleBrand, VehicleModel, VehicleGeneration, utcnow,
)
from ..security import Principal, normalize_phone, require_admin
from ..storage import get_storage
from ..services import TOW_KEYS
from ..services import (
    LOCK, RATE_KEYS, RATE_MAX, SAR_KEYS, UNITS, apply_no_show_rule, company_spend, lock_wallet, loyalty_fund, rates, topup_bonus_rate, undo_order,
    wallet_balance, partner_statement, refund_order,
)

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])

PREFIX = {"workshop": "WR", "parts": "PR", "tires": "TY", "batteries": "BT", "oils": "OI"}


class PartnerIn(BaseModel):
    kind: Literal["workshop", "parts", "tires", "batteries", "oils"]
    legal_name: str = Field(max_length=120)
    phone: str = Field(max_length=20)
    area_id: int
    map_url: str = Field(default="", max_length=300, pattern=r"^(https://.*)?$")
    google_rating: float | None = Field(default=None, ge=1, le=5)
    vat_number: str = Field(default="", pattern=r"^(3\d{13}3)?$")  # Saudi VAT numbers: 15 digits, start and end with 3
    cr_number: str = Field(default="", max_length=20, pattern=r"^\d*$")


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
    fund = loyalty_fund(db)
    return {
        "customers": db.scalar(select(func.count()).select_from(User).where(User.deleted_at.is_(None))),
        "partners": db.scalar(select(func.count()).select_from(Partner).where(Partner.active.is_(True))),
        "orders": db.scalar(select(func.count()).select_from(Order)),
        "delivered_paid": db.scalar(select(func.count()).select_from(paid)),
        "sales": round(float(db.scalar(select(func.coalesce(func.sum(paid.c.total), 0)))), 2),
        "commission": round(float(db.scalar(select(func.coalesce(
            func.sum((paid.c.total - paid.c.tow_fee) * paid.c.commission_rate), 0)))), 2),
        "tows": {"count": db.scalar(select(func.count()).select_from(paid).where(paid.c.tow_fee > 0)),
                 "collected": round(float(db.scalar(select(func.coalesce(func.sum(paid.c.tow_fee), 0)))), 2),
                 "to_drivers": round(float(db.scalar(select(func.coalesce(func.sum(paid.c.tow_driver_share), 0)))), 2)},
        "points_payouts": fund["payouts"],  # finished jobs only: a cancelled one is never paid out
        "loyalty_fund": fund,
        "wallets": {"bonus_paid_by_terbas": round(float(db.scalar(select(func.coalesce(func.sum(WalletEntry.amount), 0)).where(
            WalletEntry.kind == "bonus")) or 0), 2),
            "refunds_waiting": db.scalar(select(func.count()).select_from(Order).where(
                Order.payment_method == "cash", Order.payment_status == "refund_pending", Order.total > 0)),
            "topups_on": bool(rates(db)["topups_on"]),
            "topups_waiting": db.scalar(select(func.count()).select_from(TopupRequest).where(TopupRequest.status == "pending"))},
        # cash jobs handed over whose cash the partner never recorded: no commission, invoice or objection until someone does
        "cash_not_recorded": dict(zip(("count", "total"), db.execute(select(func.count(), func.coalesce(func.sum(Order.total), 0)).where(
            Order.status == "delivered", Order.payment_method == "cash", Order.payment_status == "unpaid", Order.total > 0)).one())),
        "objections_waiting": db.scalar(select(func.count()).select_from(Objection).where(Objection.status == "open")),
        "cancel_requests_waiting": db.scalar(select(func.count()).select_from(CancelRequest).where(CancelRequest.status == "pending")),
    }


@router.get("/rates")
def get_rates(db: Session = Depends(get_db)):
    r = rates(db)
    return [{"key": k, "label": label, "unit": UNITS.get(k, "SAR") if k in SAR_KEYS else "%",
             "percent": round(r[k], 2) if k in SAR_KEYS else round(r[k] * 100, 2)} for k, label in RATE_KEYS.items()]


class RateIn(BaseModel):
    percent: float = Field(ge=0, le=100_000)  # a percent, or riyals for the minimum


@router.put("/rates/{key}")
def set_rate(key: str, body: RateIn, db: Session = Depends(get_db)):
    """Applies to new orders only; each order keeps the rates it was made with."""
    if key not in RATE_KEYS:
        raise HTTPException(404, "غير موجود")
    if key in SAR_KEYS:
        value = body.percent
        r = rates(db)
        pair = next((pr for pr in TOW_KEYS.values() if key in pr), None)
        if pair and ((key == pair[1] and value > r[pair[0]]) or (key == pair[0] and value < r[pair[1]])):
            raise HTTPException(422, "نصيب السواق لازم يكون أقل من سعر السطحة")
    else:
        if body.percent > RATE_MAX.get(key, 40):
            raise HTTPException(422, f"الحد الأعلى {RATE_MAX.get(key, 40)}%")
        value = body.percent / 100
    row = db.get(RateSetting, key)
    if row:
        row.value = value
    else:
        db.add(RateSetting(key=key, value=value))
    db.commit()
    return get_rates(db)


# ---------- companies and wallets ----------
class CompanyIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    manager_phone: str = Field(max_length=20)
    manager_name: str = Field(default="", max_length=80)
    billing: Literal["prepaid", "monthly"] = "prepaid"
    credit_limit: float = Field(default=0, ge=0, le=10_000_000)
    approval_limit: float = Field(default=500, ge=0, le=1_000_000)
    cr_number: str = Field(default="", max_length=20, pattern=r"^\d*$")
    vat_number: str = Field(default="", pattern=r"^(3\d{13}3)?$")


@router.post("/companies", status_code=201)
def add_company(body: CompanyIn, db: Session = Depends(get_db)):
    try:
        phone = normalize_phone(body.manager_phone)
    except ValueError as e:
        raise HTTPException(422, str(e))
    u = db.scalar(select(User).where(User.phone == phone))
    if u and u.company_id:
        raise HTTPException(409, "رقم المسؤول مربوط بشركة")
    c = Company(name=body.name.strip(), billing=body.billing, credit_limit=body.credit_limit if body.billing == "monthly" else 0,
                approval_limit=body.approval_limit, cr_number=body.cr_number, vat_number=body.vat_number)
    db.add(c)
    db.flush()
    if not u:
        u = User(phone=phone, name=body.manager_name.strip())
        db.add(u)
    u.company_id, u.company_role = c.id, "manager"
    db.commit()
    return {"id": c.id}


@router.get("/companies")
def companies(db: Session = Depends(get_db)):
    out = []
    month = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    for c in db.scalars(select(Company).order_by(Company.id.desc())):
        out.append({"id": c.id, "name": c.name, "billing": c.billing, "credit_limit": c.credit_limit,
                    "balance": wallet_balance(db, "company", c.id), "month_spend": company_spend(db, c.id, month),
                    "members": db.scalar(select(func.count()).select_from(User).where(User.company_id == c.id)),
                    "active": c.active})
    return out


class PaymentIn(BaseModel):
    amount: float = Field(gt=0, le=10_000_000)
    note: str = Field(default="", max_length=200)


@router.post("/companies/{company_id}/payment")
def company_payment(company_id: int, body: PaymentIn, db: Session = Depends(get_db)):
    """A monthly-billing company paid its statement: brings the account back up to zero and no further. Money beyond what
    they owe would be a top-up, which has its own route (bank reference, and off until the wallet is registered)."""
    c = db.get(Company, company_id, with_for_update=LOCK)
    if not c:
        raise HTTPException(404, "غير موجود")
    owed = -wallet_balance(db, "company", company_id)
    if c.billing != "monthly" or owed <= 0:
        raise HTTPException(409, "ما على هالشركة مبلغ تسدده. لو تبي تزيد رصيدها، تطلب شحن من تطبيقها")
    if round(body.amount, 2) > owed:
        raise HTTPException(409, f"اللي عليها {owed:g} ريال بس. الزيادة شحن رصيد، وتطلبه من تطبيقها")
    db.add(WalletEntry(owner_type="company", owner_id=company_id, amount=round(body.amount, 2), kind="payment",
                       note=body.note or "سداد كشف شهري"))
    db.commit()
    return {"balance": wallet_balance(db, "company", company_id)}


@router.get("/topups")
def topups(db: Session = Depends(get_db)):
    out = []
    for t in db.scalars(select(TopupRequest).order_by(TopupRequest.id.desc()).limit(200)):
        if t.owner_type == "company":
            who = "شركة: " + db.get(Company, t.owner_id).name
        else:
            u = db.get(User, t.owner_id)
            who = f"عميل: {u.name or 'بدون اسم'} ({u.phone or 'محذوف'})"
        out.append({"id": t.id, "who": who, "amount": t.amount, "method": t.method, "reference": t.reference,
                    "status": t.status, "at": t.created_at.isoformat()})
    return out


class TopupDecisionIn(BaseModel):
    confirm: bool
    amount: float | None = Field(default=None, gt=0, le=10_000_000)  # what actually arrived, if different
    bank_ref: str | None = Field(default=None, max_length=40)  # the transfer's reference as the bank statement shows it


def _bank_ref(raw: str | None) -> str:
    """One way to write each bank reference, so the same transfer typed with spaces, small letters or Arabic digits
    is still recognised as the same transfer."""
    t = unicodedata.normalize("NFKC", raw or "").upper()
    t = "".join(str(unicodedata.digit(ch)) if unicodedata.category(ch) == "Nd" else ch for ch in t)
    return re.sub(r"[\W_]+", "", t)


@router.post("/topups/{topup_id}")
def decide_topup(topup_id: int, body: TopupDecisionIn, db: Session = Depends(get_db)):
    """Confirm once the transfer is in the bank: adds the amount, plus the bonus paid from Terbas's commission."""
    t = db.scalar(select(TopupRequest).where(TopupRequest.id == topup_id).with_for_update())
    if not t or t.status != "pending":
        raise HTTPException(404, "ما فيه طلب ينتظر")  # a top-up can only be confirmed once
    if body.confirm:
        if not rates(db)["topups_on"]:
            raise HTTPException(409, "الشحن موقف. رجّع التحويل لصاحبه وارفض الطلب، أو شغّل الشحن أول")
        one_at_a_time(db, LOCK_TOPUPS)  # the same bank transfer confirmed in two windows
        ref = _bank_ref(body.bank_ref)
        if len(ref) < 4:
            raise HTTPException(422, "اكتب رقم العملية من كشف حسابك البنكي. لا تأكد من صورة إيصال")
        if db.scalar(select(TopupRequest.id).where(TopupRequest.reference == ref, TopupRequest.status == "confirmed")):
            raise HTTPException(409, "هالعملية البنكية مأكد عليها شحن ثاني")
        t.reference = ref
    t.status, t.decided_at = ("confirmed" if body.confirm else "rejected"), utcnow()
    if body.confirm:
        amount = round(body.amount or t.amount, 2)
        bonus = round(amount * topup_bonus_rate(db, t.owner_type, t.method, amount), 2)
        db.add(WalletEntry(owner_type=t.owner_type, owner_id=t.owner_id, amount=amount, kind="topup", ref_id=t.id, note="شحن رصيد"))
        if bonus > 0:
            db.add(WalletEntry(owner_type=t.owner_type, owner_id=t.owner_id, amount=bonus, kind="bonus", bucket="gift", ref_id=t.id,
                               note="هدية الشحن من ترباس"))
    db.commit()
    return {"ok": True, "balance": wallet_balance(db, t.owner_type, t.owner_id)}


def _owner_name(db: Session, owner_type: str, owner_id: int) -> str:
    if owner_type == "company":
        return "شركة: " + db.get(Company, owner_id).name
    u = db.get(User, owner_id)
    return f"عميل: {u.name or 'بدون اسم'} ({u.phone or 'محذوف'})"


class SwitchIn(BaseModel):
    on: bool


@router.put("/topups")
def topups_switch(body: SwitchIn, db: Session = Depends(get_db)):
    """Wallet top-ups on or off. Off in production until the wallet is registered with SAMA (see README)."""
    r = db.get(RateSetting, "topups_on")
    if r:
        r.value = 1.0 if body.on else 0.0
    else:
        db.add(RateSetting(key="topups_on", value=1.0 if body.on else 0.0))
    db.commit()
    return {"on": body.on}


@router.get("/refunds")
def refunds_to_pay(db: Session = Depends(get_db)):
    """Orders paid in cash at the workshop or shop, then refunded after an objection or cancelled: Terbas pays the customer
    back in cash or by bank transfer (never into the wallet), then records it here. The partner owes it to Terbas."""
    out = []
    for o in db.scalars(select(Order).where(Order.payment_method == "cash", Order.payment_status.in_(("refund_pending", "refunded")),
                                            Order.status.in_(("refunded", "cancelled")), Order.total > 0).order_by(Order.id.desc()).limit(200)):
        u = db.get(User, o.user_id)
        out.append({"order_id": o.id, "title": o.title, "amount": o.total, "customer": (u.name if u else "") or "",
                    "phone": (u.phone if u else "") or "", "paid": o.payment_status == "refunded", "note": o.refund_note})
    return out


class RefundPaidIn(BaseModel):
    how: Literal["cash", "transfer"]
    ref: str = Field(default="", max_length=100)


@router.post("/refunds/{order_id}")
def refund_paid(order_id: int, body: RefundPaidIn, db: Session = Depends(get_db)):
    o = db.get(Order, order_id, with_for_update=LOCK)
    if not o or o.payment_method != "cash" or o.payment_status != "refund_pending":
        raise HTTPException(404, "ما فيه استرجاع ينتظر")
    o.payment_status = "refunded"
    o.refund_note = ("كاش" if body.how == "cash" else "تحويل بنكي") + (f" · {body.ref.strip()}" if body.ref.strip() else "")
    db.commit()
    return {"ok": True}


@router.get("/unlisted-cars")
def unlisted_cars(db: Session = Depends(get_db)):
    """Cars customers typed in because their make or model wasn't in the list, grouped so the admin can add each once."""
    groups: dict[tuple[str, str], dict] = {}
    for c in db.scalars(select(Car).where(Car.model_id.is_(None)).order_by(Car.id)):
        b = db.get(VehicleBrand, c.brand_id) if c.brand_id else None
        make = b.name_ar if b else c.custom_make
        key = (make.strip().lower(), c.custom_model.strip().lower())
        g = groups.setdefault(key, {"brand_id": c.brand_id, "make": make, "model": c.custom_model, "years": set(),
                                    "car_ids": []})
        g["years"].add(c.year)
        g["car_ids"].append(c.id)
    return [{**g, "years": sorted(g["years"]), "cars": len(g["car_ids"])} for g in groups.values()]


class AddVehicleIn(BaseModel):
    car_ids: list[int] = Field(default_factory=list, max_length=500)
    brand_id: int | None = None  # an existing make, or a new one by name
    brand_ar: str = Field(default="", max_length=60)
    brand_en: str = Field(default="", max_length=60)
    model_ar: str = Field(min_length=1, max_length=60)
    model_en: str = Field(min_length=1, max_length=60)
    year_from: int = Field(ge=1970, le=2035)
    year_to: int = Field(ge=1970, le=2035)


@router.post("/vehicles", status_code=201)
def add_vehicle(body: AddVehicleIn, db: Session = Depends(get_db)):
    """Adds a make, model and years to the catalog and moves the customers' typed-in cars onto it."""
    if body.year_to < body.year_from:
        raise HTTPException(422, "سنة النهاية قبل البداية")
    b = db.get(VehicleBrand, body.brand_id) if body.brand_id else \
        db.scalar(select(VehicleBrand).where(VehicleBrand.name_ar == body.brand_ar.strip()))
    if not b:
        if len(body.brand_ar.strip()) < 2 or len(body.brand_en.strip()) < 2:
            raise HTTPException(422, "اكتب اسم الماركة بالعربي والإنجليزي")
        b = VehicleBrand(name_ar=body.brand_ar.strip(), name_en=body.brand_en.strip(), sort=999)
        db.add(b)
        db.flush()
    m = db.scalar(select(VehicleModel).where(VehicleModel.brand_id == b.id, VehicleModel.name_en == body.model_en.strip()))
    if not m:
        m = VehicleModel(brand_id=b.id, name_ar=body.model_ar.strip(), name_en=body.model_en.strip())
        db.add(m)
        db.flush()
    g = VehicleGeneration(model_id=m.id, year_from=body.year_from, year_to=body.year_to)
    db.add(g)
    db.flush()
    moved = 0
    for cid in body.car_ids:
        c = db.get(Car, cid)
        if c and c.model_id is None and body.year_from <= c.year <= body.year_to:
            c.brand_id, c.model_id, c.generation_id = b.id, m.id, g.id
            c.custom_make = c.custom_model = ""
            moved += 1
    db.commit()
    return {"brand_id": b.id, "model_id": m.id, "generation_id": g.id, "cars_moved": moved}


@router.get("/tow-drivers")
def tow_drivers(db: Session = Depends(get_db)):
    return [{"id": d.id, "name": d.name, "phone": d.phone, "active": d.active}
            for d in db.scalars(select(TowDriver).order_by(TowDriver.id))]


class TowDriverIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    phone: str = Field(max_length=20)


@router.post("/tow-drivers", status_code=201)
def add_tow_driver(body: TowDriverIn, db: Session = Depends(get_db)):
    try:
        phone = normalize_phone(body.phone)
    except ValueError as e:
        raise HTTPException(422, str(e))
    d = TowDriver(name=body.name.strip(), phone=phone)
    db.add(d)
    db.commit()
    return {"id": d.id}


@router.delete("/tow-drivers/{did}")
def remove_tow_driver(did: int, db: Session = Depends(get_db)):
    d = db.get(TowDriver, did)
    if not d:
        raise HTTPException(404, "غير موجود")
    d.active = False
    db.commit()
    return {"ok": True}


@router.get("/objections")
def objections(db: Session = Depends(get_db)):
    out = []
    for ob in db.scalars(select(Objection).order_by(Objection.id.desc()).limit(200)):
        o, pt, u = db.get(Order, ob.order_id), db.get(Partner, ob.partner_id), db.get(User, ob.user_id)
        out.append({"id": ob.id, "order_id": o.id, "title": o.title, "total": o.total, "payment_method": o.payment_method,
                    "partner": f"{pt.legal_name} ({pt.code})", "customer": (u.name or "عميل") if u else "محذوف",
                    "reason": ob.reason, "status": ob.status, "note": ob.decision_note, "at": ob.created_at.isoformat()})
    return out


class ObjectionDecisionIn(BaseModel):
    decision: Literal["refund", "release"]
    note: str = Field(default="", max_length=300)


@router.post("/objections/{oid}")
def decide_objection(oid: int, body: ObjectionDecisionIn, db: Session = Depends(get_db)):
    """Refund: the order is undone and the customer gets everything back. Release: the money goes to the partner."""
    ob = db.scalar(select(Objection).where(Objection.id == oid).with_for_update())
    if not ob or ob.status != "open":
        raise HTTPException(404, "ما فيه اعتراض ينتظر")
    o = db.get(Order, ob.order_id, populate_existing=True, with_for_update=LOCK)
    if body.decision == "refund":
        if o.status != "delivered":
            raise HTTPException(409, "الطلب مو بحالة تقبل الاسترجاع")
        refund_order(db, o)
    ob.status = "refunded" if body.decision == "refund" else "released"
    ob.decision_note, ob.decided_at = body.note.strip(), utcnow()
    db.commit()
    return {"ok": True, "order_status": o.status, "payment_status": o.payment_status}


@router.get("/genuine-invoices")
def genuine_invoices(db: Session = Depends(get_db)):
    st, out = get_storage(), []
    for i in db.scalars(select(GenuineInvoice).order_by(GenuineInvoice.id.desc()).limit(200)):
        pt, pr = db.get(Partner, i.partner_id), db.get(Product, i.product_id)
        out.append({"id": i.id, "partner": f"{pt.legal_name} ({pt.code})", "product": pr.name if pr else "",
                    "part_number": pr.part_number if pr else "", "supplier_name": i.supplier_name, "supplier_vat": i.supplier_vat,
                    "quantity": i.quantity, "status": i.status, "note": i.note, "image_url": st.url(i.image_key),
                    "at": i.created_at.isoformat()})
    return out


class GenuineDecisionIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=300)


@router.post("/genuine-invoices/{iid}")
def decide_genuine_invoice(iid: int, body: GenuineDecisionIn, db: Session = Depends(get_db)):
    """Approve only after the invoice's QR shows a dealer or authorised distributor and the part and quantity match."""
    i = db.scalar(select(GenuineInvoice).where(GenuineInvoice.id == iid).with_for_update())
    if not i or i.status != "pending":
        raise HTTPException(404, "ما فيه فاتورة تنتظر")
    i.status, i.note, i.decided_at = ("approved" if body.approve else "rejected"), body.note.strip(), utcnow()
    db.commit()
    return {"ok": True}


class FraudIn(BaseModel):
    order_id: int | None = None
    reason: str = Field(min_length=10, max_length=500)
    evidence: str = Field(min_length=5, max_length=500)  # e.g. the dealer's report on the part


@router.post("/partners/{pid}/fraud", status_code=201)
def record_fraud(pid: int, body: FraudIn, db: Session = Depends(get_db)):
    """Never automatic: the admin records a proven case of fake parts sold as genuine, with the reason and evidence.
    The customer gets the whole order back, the shop is suspended, and the penalty is added to what it owes
    (taken from money held for it first, the rest stays as a debt)."""
    pt = db.get(Partner, pid)
    if not pt:
        raise HTTPException(404, "غير موجود")
    if body.order_id is not None:
        o = db.get(Order, body.order_id, populate_existing=True, with_for_update=LOCK)
        if not o or o.partner_id != pid:
            raise HTTPException(404, "الطلب مو لهالمحل")
        if db.scalar(select(PartnerPenalty.id).where(PartnerPenalty.order_id == o.id).limit(1)):
            raise HTTPException(409, "هالطلب مسجل عليه غش من قبل، والغرامة وحدة عن كل حالة")
        if o.status == "delivered":
            refund_order(db, o)
            ob = db.scalar(select(Objection).where(Objection.order_id == o.id, Objection.status == "open"))
            if ob:
                ob.status, ob.decision_note, ob.decided_at = "refunded", "غش قطع أصلية", utcnow()
    pt.active = False
    db.add(PartnerPenalty(partner_id=pid, order_id=body.order_id, amount=rates(db)["fraud_penalty"],
                          reason=body.reason.strip(), evidence=body.evidence.strip()))
    db.commit()
    return partner_statement(db, pid)


@router.get("/payouts")
def payouts(db: Session = Depends(get_db)):
    """Per partner: what Terbas owes them, what they owe Terbas, and what's still held for objections."""
    out = []
    for pt in db.scalars(select(Partner).order_by(Partner.code)):
        st = partner_statement(db, pt.id)
        if not st["lines"] and not st["settlements"]:
            continue
        out.append({"partner_id": pt.id, "partner": f"{pt.legal_name} ({pt.code})", **{k: st[k] for k in (
            "due_to_partner", "due_from_partner", "held", "paid_to_partner", "received_from_partner", "balance")}})
    return out


@router.get("/partners/{pid}/statement")
def statement(pid: int, db: Session = Depends(get_db)):
    if not db.get(Partner, pid):
        raise HTTPException(404, "غير موجود")
    return partner_statement(db, pid)


class SettlementIn(BaseModel):
    direction: Literal["to_partner", "from_partner"]
    amount: float = Field(gt=0, le=10_000_000)
    note: str = Field(default="", max_length=200)


@router.post("/partners/{pid}/settlement", status_code=201)
def settle(pid: int, body: SettlementIn, db: Session = Depends(get_db)):
    """Record money that actually moved: Terbas paid the partner, or the partner paid Terbas."""
    if not db.get(Partner, pid):
        raise HTTPException(404, "غير موجود")
    amount = round(body.amount if body.direction == "to_partner" else -body.amount, 2)
    db.add(PartnerSettlement(partner_id=pid, amount=amount, note=body.note.strip()))
    db.commit()
    return partner_statement(db, pid)


@router.get("/cancel-requests")
def cancel_requests(db: Session = Depends(get_db)):
    out = []
    for r in db.scalars(select(CancelRequest).order_by(CancelRequest.id.desc()).limit(200)):
        o, pt = db.get(Order, r.order_id), db.get(Partner, r.partner_id)
        out.append({"id": r.id, "order_id": r.order_id, "title": o.title, "order_status": o.status,
                    "partner": f"{pt.legal_name} ({pt.code})", "reason": r.reason, "status": r.status,
                    "at": r.created_at.isoformat()})
    return out


class DecisionIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=300)


@router.post("/cancel-requests/{req_id}")
def decide_cancel(req_id: int, body: DecisionIn, db: Session = Depends(get_db)):
    """Approve: the order is cancelled and counts against the workshop's commitment. Reject: the job goes on."""
    r = db.get(CancelRequest, req_id)
    o = r and db.get(Order, r.order_id, with_for_update=LOCK)
    if r:
        db.refresh(r)
    if not r or r.status != "pending":
        raise HTTPException(404, "ما فيه طلب ينتظر")
    if body.approve and o.status not in ("pending_confirm", "confirmed", "in_progress"):
        raise HTTPException(409, "الطلب خلص أو انلغى من قبل. ارفض طلب الإلغاء عشان يتقفل")
    r.status, r.decision_note, r.decided_at = ("approved" if body.approve else "rejected"), body.note.strip(), utcnow()
    if body.approve:
        o.status, o.cancelled_by, o.cancel_reason = "cancelled", "partner", "ألغته الورشة بموافقة ترباس: " + r.reason[:150]
        undo_order(db, o)
    db.commit()
    return {"ok": True}


@router.get("/no-shows")
def no_show_list(db: Session = Depends(get_db)):
    out = []
    for o in db.scalars(select(Order).where(Order.no_show.is_(True)).order_by(Order.id.desc()).limit(200)):
        u, pt = db.get(User, o.user_id), db.get(Partner, o.partner_id)
        out.append({"order_id": o.id, "title": o.title, "customer": f"{u.name or 'بدون اسم'} ({u.phone or 'محذوف'})",
                    "partner": pt.code, "suspended_until": u.suspended_until and u.suspended_until.isoformat(),
                    "user_id": u.id, "at": o.updated_at.isoformat()})
    return out


@router.post("/no-shows/{order_id}/undo")
def undo_no_show(order_id: int, db: Session = Depends(get_db)):
    """The customer showed it was a mistake: remove the no-show and lift the suspension if it no longer applies."""
    o = db.get(Order, order_id)
    if not o or not o.no_show:
        raise HTTPException(404, "غير موجود")
    o.no_show = False
    db.flush()
    u = db.get(User, o.user_id)
    u.suspended_until = None
    apply_no_show_rule(db, u)
    db.commit()
    return {"ok": True}


@router.get("/partners")
def partners(db: Session = Depends(get_db)):
    return [{"id": p.id, "code": p.code, "kind": p.kind, "legal_name": p.legal_name, "phone": p.phone,
             "area_id": p.area_id, "google_rating": p.google_rating, "active": p.active, "vat_number": p.vat_number,
             "cr_number": p.cr_number}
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
                phone=phone, area_id=body.area_id, map_url=body.map_url, google_rating=body.google_rating,
                vat_number=body.vat_number, cr_number=body.cr_number)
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
