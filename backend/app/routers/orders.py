"""Orders, in-app chat and reviews. Every route checks that the caller owns the order."""
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import push
from ..config import get_settings
from ..db import get_db
from ..models import (
    Area, CancelRequest, Car, Company, Message, Offer, Order, OrderAddon, OrderPhoto, Partner, PointsEntry, Product, Redemption, Report, Review,
    ServiceDef, User, WarrantyReview, utcnow, Objection, Invoice,
)
from ..invoices import invoice_out, issue_invoice
from ..storage import MAX_BYTES, get_storage, prepare_image
from ..security import Principal, current_principal, require_customer, require_partner
from ..services import TOW_KEYS
from ..services import (
    LOCK, apply_no_show_rule, award_points_if_due, best_offer_for_car, car_owner_ok, car_summary, company_spend, lock_wallet,
    partner_ratings, undo_order, wallet_charge, mask_contacts, order_rates,
    points_balance, redemption_points, reward_for, objection_window_open, partner_base, rates, genuine_left, is_genuine,
    one_line, order_wallet, plain_name,
)

router = APIRouter(prefix="/orders", tags=["orders"])


def _utc(at: datetime | None) -> datetime | None:
    """Times are kept in UTC without a zone; "10:00+03:00" from a phone is 07:00."""
    return at.astimezone(timezone.utc).replace(tzinfo=None) if at and at.tzinfo else at


class OrderIn(BaseModel):
    offer_id: int | None = None
    service_def_id: int | None = None  # with auto_pick: Terbas picks the best-rated workshop for this car
    auto_pick: bool = False
    area_id: int | None = None
    tow: bool = False  # a tow truck takes the car to the workshop
    tow_trip: Literal["one_way", "round"] = "one_way"  # and back, if round
    tow_truck: Literal["regular", "hydraulic"] = "regular"
    tow_address: str = Field(default="", max_length=300)
    product_id: int | None = None
    car_id: int
    quantity: int = Field(default=1, ge=1, le=20)
    delivery_option: Literal["pickup", "to_workshop", "to_customer"] = "pickup"
    # mada, Apple Pay and STC Pay go through one payment provider once it's contracted
    payment_method: Literal["cash", "mada", "apple_pay", "stc_pay", "tamara", "tabby", "wallet", "company"] = "cash"
    use_points: bool = False
    expected_total: float | None = None  # the total the customer saw; if the price changed since, they're asked again
    expected_grade: str = Field(default="", max_length=30)  # and the grade: someone who saw "أصلي" never gets commercial silently
    appointment_at: datetime | None = None
    delivery_address: str = Field(default="", max_length=300)
    note: str = Field(default="", max_length=500)  # what the customer sees or hears, e.g. "صوت طقطقة من الأمام"

    @model_validator(mode="after")
    def _one_item(self):
        if self.auto_pick and self.service_def_id and not self.offer_id and not self.product_id:
            pass
        elif (self.offer_id is None) == (self.product_id is None):
            raise ValueError("اختر خدمة أو منتج واحد")
        if self.tow and self.product_id:
            raise ValueError("السطحة للخدمات بس")
        if self.tow and len(self.tow_address.strip()) < 5:
            raise ValueError("اكتب وين السطحة تاخذ السيارة")
        if self.offer_id and self.delivery_option != "pickup":
            raise ValueError("التوصيل للمنتجات فقط")
        if self.product_id and self.use_points:
            raise ValueError("النقاط تُستبدل بخدمات أجرة اليد فقط")
        if self.delivery_option != "pickup" and len(self.delivery_address.strip()) < 5:
            raise ValueError("اكتب عنوان التوصيل")
        return self


def _same_company(db: Session, o: Order, user_id: int) -> bool:
    if not o.company_id:
        return False
    u = db.get(User, user_id)
    return bool(u and u.company_id == o.company_id)


def _best_workshop(db: Session, service_def_id: int, car: Car, area_id: int | None) -> int:
    """The highest-rated workshop that does this job for this car (cheaper wins a tie)."""
    q = select(Offer.partner_id).join(Partner, Partner.id == Offer.partner_id).where(
        Offer.service_def_id == service_def_id, Offer.active.is_(True), Partner.active.is_(True), Partner.kind == "workshop")
    if area_id:
        q = q.where(Partner.area_id == area_id)
    pids = sorted(set(db.scalars(q)))
    ratings = partner_ratings(db, pids)
    best = None
    for pid in pids:
        off = best_offer_for_car(db, pid, service_def_id, car)
        if not off:
            continue
        pt = db.get(Partner, pid)
        score = ratings[pid]["app_rating"] if ratings[pid]["app_rating"] is not None else (pt.google_rating or 0)
        key = (score, -off.price)
        if best is None or key > best[0]:
            best = (key, off.id)
    if not best:
        raise HTTPException(404, "ما لقينا ورشة تسوي هالخدمة لسيارتك")
    return best[1]


def _load(db: Session, order_id: int, p: Principal, change: bool = False) -> Order:
    """The order, if this person may see it. change=True: they're about to change it, so the row is locked (two requests
    at once go one after the other, the second seeing what the first did), and in a company only the person who made the
    order or a manager may do it."""
    o = db.get(Order, order_id, populate_existing=True, with_for_update=LOCK) if change else db.get(Order, order_id)
    # a company's order belongs to the company: someone who left it no longer has it
    ok = o and ((p.role == "customer" and (_same_company(db, o, p.id) if o.company_id else o.user_id == p.id)) or
                (p.role == "partner" and o.partner_id == p.id and o.approval not in ("pending", "rejected"))
                or p.role == "admin")
    if not ok:
        raise HTTPException(404, "الطلب غير موجود")
    if change and p.role == "customer" and o.user_id != p.id and db.get(User, p.id).company_role != "manager":
        raise HTTPException(403, "هذا طلب زميلك. يغيّره هو أو مسؤول الشركة")
    return o


def _mine(db: Session, user_id: int):
    """A customer's orders: their own, plus the company's while they're in one."""
    own = (Order.user_id == user_id) & Order.company_id.is_(None)
    u = db.get(User, user_id)
    return own | (Order.company_id == u.company_id) if u.company_id else own


def _over_limits(db: Session, company: Company, order_total: float, adding: float) -> bool:
    """Needs the manager: the order passes their limit, or this spending passes the month's budget."""
    month = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return bool(order_total > company.approval_limit or
                (company.monthly_budget and company_spend(db, company.id, month) + adding > company.monthly_budget))


def _view(db: Session, o: Order, role: str) -> dict:
    d = {
        "id": o.id, "title": o.title, "status": o.status, "payment_status": o.payment_status,
        "payment_method": o.payment_method, "labor_price": o.labor_price, "parts_price": o.parts_price,
        "quantity": o.quantity, "delivery_option": o.delivery_option, "delivery_fee": o.delivery_fee,
        "points_discount": o.points_discount, "total": o.total, "warranty_days": o.warranty_days,
        "car": o.car_summary, "appointment_at": o.appointment_at and o.appointment_at.isoformat(),
        "delivered_at": o.delivered_at and o.delivered_at.isoformat(), "created_at": o.created_at.isoformat(),
        "cancel_reason": o.cancel_reason, "note": o.customer_note, "no_show": o.no_show,
    }
    st = get_storage()
    d["photos"] = {ph.kind: st.url(ph.image_key) for ph in db.scalars(select(OrderPhoto).where(OrderPhoto.order_id == o.id)
                                                                       .order_by(OrderPhoto.id))}
    d["photos_required"] = _needs_photos(db, o)
    d["has_invoice"] = (o.status == "delivered" and o.payment_status == "paid") or (
        o.status == "refunded" and db.scalar(select(Invoice.id).where(Invoice.order_id == o.id)) is not None)
    ob = db.scalar(select(Objection).where(Objection.order_id == o.id))
    d["objection"] = {"status": ob.status, "reason": ob.reason, "note": ob.decision_note} if ob else None
    d["objection_until"] = o.objection_until and o.objection_until.isoformat()
    d["can_object"] = role == "customer" and not ob and o.payment_status == "paid" and objection_window_open(o)
    d["money_held"] = o.status == "delivered" and ((ob is not None and ob.status == "open") or objection_window_open(o))
    d.update(tow=o.tow, tow_trip=o.tow_trip or ("round" if o.tow else ""), tow_truck=o.tow_truck or ("regular" if o.tow else ""),
             tow_fee=o.tow_fee, approval=o.approval, genuine=o.genuine,
             company=bool(o.company_id))
    if o.tow and (role != "partner" or o.status in ("confirmed", "in_progress", "delivered")):
        d["tow_address"] = o.tow_address
    d["addons"] = [{"id": a.id, "kind": a.kind, "title": a.title, "price": a.price, "reason": a.reason,
                    "status": a.status} for a in db.scalars(select(OrderAddon).where(OrderAddon.order_id == o.id)
                                                            .order_by(OrderAddon.id))]
    partner = db.get(Partner, o.partner_id)
    if role == "customer":
        d["provider_code"] = partner.code
        d["delivery_address"] = o.delivery_address
        # location only after the partner accepts; name and phone never
        if o.status in ("confirmed", "in_progress", "delivered"):
            d["provider_map_url"] = partner.map_url
        d["can_review"] = (o.status == "delivered" and o.payment_status == "paid"
                           and db.scalar(select(Review.id).where(Review.order_id == o.id)) is None)
        d["can_review_warranty"] = _warranty_review_open(db, o)
    elif role == "partner":
        u = db.get(User, o.user_id)
        d["customer_name"] = (u.name.split()[0] if u and u.name else "عميل")
        d["commission_rate"] = o.commission_rate
        d["commission"] = round(partner_base(o) * o.commission_rate, 2)
        d["loyalty_rate"] = o.loyalty_rate
        d["loyalty"] = round(partner_base(o) * o.loyalty_rate, 2)
        cr = db.scalar(select(CancelRequest).where(CancelRequest.order_id == o.id).order_by(CancelRequest.id.desc()).limit(1))
        d["cancel_request"] = {"status": cr.status, "reason": cr.reason, "note": cr.decision_note} if cr else None
        if o.delivery_address and o.status in ("confirmed", "in_progress", "delivered"):
            d["delivery_address"] = o.delivery_address
        red = db.scalar(select(Redemption).where(Redemption.order_id == o.id))
        d["points_payout_from_terbas"] = red.platform_payout if red else 0
    else:
        u = db.get(User, o.user_id)
        car = db.get(Car, o.car_id) if o.car_id else None
        area = db.get(Area, partner.area_id) if partner.area_id else None
        d.update(user_id=o.user_id, partner_id=o.partner_id, partner_name=partner.legal_name,
                 commission_rate=o.commission_rate, delivery_address=o.delivery_address,
                 customer_phone=(u.phone if u else "") or "", plate=(car.plate if car else ""),
                 partner_map_url=partner.map_url or "", partner_area=area.name if area else "")
    return d


STATUS_AR = {"confirmed": "تم قبول طلبك", "in_progress": "بدأ الشغل على طلبك", "delivered": "تم تسليم طلبك",
             "cancelled": "انلغى الطلب", "refunded": "استرجعت فلوس طلبك"}


class ObjectionIn(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


@router.post("/{order_id}/objection", status_code=201)
def object_to_order(order_id: int, body: ObjectionIn, bg: BackgroundTasks, p: Principal = Depends(require_customer),
                    db: Session = Depends(get_db)):
    """Within 3 days of a job (7 for an unused part) the customer can say it wasn't right. The partner's money stays held
    until Terbas decides; the warranty is separate and stays as it is."""
    o = _load(db, order_id, p, change=True)
    if db.scalar(select(Objection.id).where(Objection.order_id == o.id)):
        raise HTTPException(409, "اعترضت على هالطلب من قبل")
    if o.payment_status != "paid" or not objection_window_open(o):
        raise HTTPException(409, "مدة الاعتراض خلصت. لو فيه مشكلة بالشغل، الضمان يغطيك، كلم الدعم الفني")
    db.add(Objection(order_id=o.id, user_id=o.user_id, partner_id=o.partner_id, reason=mask_contacts(body.reason.strip(), 500)))
    db.commit()
    _notify(bg, db, "partner", o.partner_id, "اعتراض على طلب", f"#{o.id} · {o.title}. ترباس تراجع الاعتراض والمبلغ محجوز لين القرار.", o.id)
    return _view(db, o, "customer")


def _notify(bg: BackgroundTasks, db: Session, role: str, subject_id: int, title: str, body: str, order_id: int):
    tokens = push.tokens_for(db, role, subject_id)
    if tokens:
        bg.add_task(push.send, tokens, title, body, {"order_id": order_id})


def _warranty_review_open(db: Session, o: Order) -> bool:
    if o.status != "delivered" or not o.delivered_at or o.warranty_days <= 0:
        return False
    if utcnow() < o.delivered_at + timedelta(days=o.warranty_days):
        return False
    return db.scalar(select(WarrantyReview.id).where(WarrantyReview.order_id == o.id)) is None


@router.post("", status_code=201)
def create_order(body: OrderIn, bg: BackgroundTasks, p: Principal = Depends(require_customer),
                 db: Session = Depends(get_db)):
    s = get_settings()
    # one order at a time per person, so the same points or open-order slot can't be used twice
    user = db.get(User, p.id, populate_existing=True, with_for_update=LOCK)
    if user.suspended_until and user.suspended_until > utcnow():
        raise HTTPException(403, f"حسابك موقوف عن الطلبات لين {user.suspended_until:%Y-%m-%d} بسبب عدم الحضور أكثر من مرة. "
                                 "لو فيه خطأ كلم الدعم الفني من حسابك.")
    car = db.get(Car, body.car_id)
    if not car_owner_ok(db, car, p.id):
        raise HTTPException(422, "سجّل سيارتك أول")
    company = db.get(Company, user.company_id) if user.company_id else None
    if company and not company.active:
        raise HTTPException(403, "حساب الشركة موقوف")
    if company:
        body.payment_method = "company"
    elif body.payment_method == "company":
        raise HTTPException(422, "الدفع بحساب الشركة لموظفي الشركات")
    if company and car.company_id != company.id:
        raise HTTPException(422, "حساب الشركة لسيارات الشركة بس")
    if company:
        lock_wallet(db, "company", company.id)  # before the product's lock, same order everywhere
    if body.auto_pick and not body.offer_id and not body.product_id:
        body.offer_id = _best_workshop(db, body.service_def_id, car, body.area_id)
    open_count = db.scalar(select(func.count()).select_from(Order).where(
        Order.user_id == p.id, Order.status.in_(("pending_confirm", "confirmed", "in_progress"))))
    if open_count >= s.max_open_orders:
        raise HTTPException(429, "عندك طلبات مفتوحة كثير، أنهِ بعضها أول")
    o = Order(user_id=p.id, car_id=car.id, car_summary=car_summary(db, car), quantity=body.quantity,
              delivery_option=body.delivery_option, payment_method=body.payment_method,
              appointment_at=_utc(body.appointment_at), labor_price=0.0, parts_price=0.0, delivery_fee=0.0,
              points_discount=0.0, warranty_days=0, status="pending_confirm", payment_status="unpaid",
              delivery_address=mask_contacts(one_line(body.delivery_address), 300) if body.delivery_option != "pickup" else "",
              customer_note=mask_contacts(body.note.strip(), 500), company_id=company.id if company else None,
              tow=body.tow, tow_trip=body.tow_trip if body.tow else "", tow_truck=body.tow_truck if body.tow else "",
              tow_fee=rates(db)[TOW_KEYS[(body.tow_truck, body.tow_trip)][0]] if body.tow else 0.0,
              tow_driver_share=rates(db)[TOW_KEYS[(body.tow_truck, body.tow_trip)][1]] if body.tow else 0.0,
              tow_address=mask_contacts(one_line(body.tow_address), 300) if body.tow else "")
    redemption = None
    if body.offer_id:
        picked = db.get(Offer, body.offer_id)
        partner = picked and db.get(Partner, picked.partner_id)
        if not picked or not picked.active or not partner or not partner.active:
            raise HTTPException(404, "العرض غير متاح")
        # the price is always the workshop's price for this exact car, whichever row the customer tapped
        off = best_offer_for_car(db, partner.id, picked.service_def_id, car)
        if not off:
            raise HTTPException(422, "هالورشة ما تقدم هالخدمة لسيارتك")
        sd = db.get(ServiceDef, off.service_def_id)
        o.partner_id, o.offer_id, o.title = partner.id, off.id, sd.name
        o.labor_price, o.warranty_days, o.quantity = off.price, off.warranty_days, 1
        o.duration_days = off.duration_days
        if body.use_points:
            reward = reward_for(db, sd.id, car.brand_id)
            if not reward:
                raise HTTPException(422, "هذي الخدمة ما تُستبدل بالنقاط")
            cost = redemption_points(db, reward, off.price)
            if points_balance(db, p.id) < cost:
                raise HTTPException(422, f"تحتاج {cost} نقطة لهالخدمة")
            o.points_discount = off.price
            redemption = (reward, off.price * s.redemption_platform_share, cost)
    else:
        pr = db.get(Product, body.product_id, populate_existing=True, with_for_update=LOCK)  # the last piece sells once
        partner = pr and db.get(Partner, pr.partner_id)
        if not pr or not pr.active or not partner or not partner.active:
            raise HTTPException(404, "المنتج غير متاح")
        if pr.stock < body.quantity:
            raise HTTPException(409, "الكمية غير متوفرة")
        left = genuine_left(db, pr)
        if 0 < left < body.quantity:  # part of the order would be commercial without the customer knowing
            raise HTTPException(409, f"الباقي أصلي من هالقطعة {left} بس. قلل الكمية")
        if is_genuine(body.expected_grade) and pr.kind == "parts" and left <= 0:
            raise HTTPException(409, "خلصت الكمية الأصلية من هالقطعة، والباقي عند المحل تجاري")
        pr.stock -= body.quantity
        o.partner_id, o.product_id = partner.id, pr.id
        o.title = pr.name if left > 0 or pr.kind != "parts" else plain_name(pr.name)
        o.parts_price = round(pr.price * body.quantity, 2)
        o.warranty_days = pr.warranty_days
        o.delivery_fee = {"pickup": 0, "to_workshop": s.delivery_fee_to_workshop,
                          "to_customer": s.delivery_fee_to_customer}[body.delivery_option]
    o.commission_rate, o.loyalty_rate, o.genuine = order_rates(db, partner.kind, pr if body.product_id else None, o.quantity)
    o.total = round(o.labor_price + o.parts_price + o.delivery_fee + o.tow_fee - o.points_discount, 2)
    if body.expected_total is not None and abs(body.expected_total - o.total) > 0.011:
        raise HTTPException(409, f"السعر تغيّر، والإجمالي الحين {o.total:.2f} ريال. راجعه وأرسل مرة ثانية لو يناسبك")
    if company and user.company_role != "manager" and _over_limits(db, company, o.total, o.total):
        o.approval = "pending"  # the manager approves first
    db.add(o)
    db.flush()
    if o.payment_method in ("wallet", "company"):
        wallet_charge(db, o, o.total, o.title)
    if redemption:
        reward, payout, cost = redemption
        db.add(PointsEntry(user_id=p.id, points=-cost, kind="spend", reason="استبدال نقاط", order_id=o.id))
        db.add(Redemption(user_id=p.id, reward_id=reward.id, order_id=o.id, points=cost,
                          platform_payout=round(payout, 2)))
    db.commit()
    if o.approval != "pending":
        _notify(bg, db, "partner", o.partner_id, "طلب جديد", f"#{o.id} · {o.title}", o.id)
    return _view(db, o, "customer")


@router.get("")
def list_orders(p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    q = select(Order).order_by(Order.id.desc()).limit(100)
    if p.role == "customer":
        q = q.where(_mine(db, p.id))
    elif p.role == "partner":
        q = q.where(Order.partner_id == p.id, Order.approval.not_in(("pending", "rejected")))
    return [_view(db, o, p.role) for o in db.scalars(q)]


@router.get("/conversations")
def conversations(p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    """One row per order for the chats tab: who it's with and the last message, newest first."""
    q = select(Order).order_by(Order.id.desc()).limit(100)
    if p.role == "customer":
        q = q.where(_mine(db, p.id))
    else:
        q = q.where(Order.partner_id == p.id, Order.approval.not_in(("pending", "rejected")))
    rows = []
    for o in db.scalars(q):
        last = db.scalar(select(Message).where(Message.order_id == o.id).order_by(Message.id.desc()).limit(1))
        if p.role == "customer":
            with_ = db.get(Partner, o.partner_id).code
        else:
            u = db.get(User, o.user_id)
            with_ = u.name.split()[0] if u and u.name else "عميل"
        rows.append({"order_id": o.id, "title": o.title, "status": o.status, "with": with_,
                     "last_message": last.body if last else "", "last_from": last.sender_role if last else None,
                     "last_at": (last.created_at if last else o.created_at).isoformat(), "has_messages": last is not None})
    rows.sort(key=lambda r: (r["has_messages"], r["last_at"]), reverse=True)
    return rows


@router.get("/{order_id}")
def get_order(order_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return _view(db, _load(db, order_id, p), p.role)


# ---------- partner moves the order forward ----------
TRANSITIONS = {
    "confirm": ({"pending_confirm"}, "confirmed"),
    "start": ({"confirmed"}, "in_progress"),
    "deliver": ({"confirmed", "in_progress"}, "delivered"),  # "تم التسليم"
}


class StepIn(BaseModel):
    appointment_at: datetime | None = None


def _objection_end(o: Order, start: datetime) -> datetime:
    s = get_settings()
    return start + timedelta(days=s.objection_days_shop if o.product_id else s.objection_days_workshop)


def _partner_step(db: Session, order_id: int, action: str, p: Principal, body: "StepIn | None",
                  bg: BackgroundTasks) -> dict:
    o = _load(db, order_id, p, change=True)
    allowed_from, to = TRANSITIONS[action]
    if o.status not in allowed_from:
        raise HTTPException(409, "ما يمديك تسوي هالخطوة الحين")
    if to == "delivered" and _needs_photos(db, o) and _missing_photos(db, o):
        raise HTTPException(409, "صوّر القطعة القديمة والجديدة (4 صور) قبل التسليم")
    o.status = to
    if action == "confirm":
        o.confirmed_at = utcnow()
        if body and body.appointment_at:
            o.appointment_at = _utc(body.appointment_at)
    if to == "delivered":
        o.delivered_at = utcnow()
        # pressed days before the appointment, the customer's days still count from the appointment
        start = max(o.delivered_at, min(o.appointment_at or o.delivered_at, o.delivered_at + timedelta(days=30)))
        o.objection_until = _objection_end(o, start)
        if o.payment_method in ("wallet", "company") or o.total <= 0:
            o.payment_status = "paid"  # already taken from the wallet / company account, or covered by points
        award_points_if_due(db, o)
    db.commit()
    _notify(bg, db, "customer", o.user_id, STATUS_AR[to], o.title, o.id)
    return _view(db, o, "partner")


@router.post("/{order_id}/confirm")
def confirm(order_id: int, bg: BackgroundTasks, body: StepIn | None = None,
            p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    return _partner_step(db, order_id, "confirm", p, body, bg)


@router.post("/{order_id}/start")
def start(order_id: int, bg: BackgroundTasks, p: Principal = Depends(require_partner),
          db: Session = Depends(get_db)):
    return _partner_step(db, order_id, "start", p, None, bg)


@router.post("/{order_id}/deliver")
def deliver(order_id: int, bg: BackgroundTasks, p: Principal = Depends(require_partner),
            db: Session = Depends(get_db)):
    """"تم التسليم" — opens the review once the order is also paid."""
    return _partner_step(db, order_id, "deliver", p, None, bg)


@router.post("/{order_id}/cash-received")
def cash_received(order_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    """Cash orders: the partner (or admin) records payment. Card/BNPL will come from the gateway webhook."""
    if p.role not in ("partner", "admin"):
        raise HTTPException(403, "غير مصرح")
    o = _load(db, order_id, p, change=True)
    if o.payment_method != "cash" or o.status in ("cancelled", "refunded") or o.payment_status not in ("unpaid", "paid"):
        raise HTTPException(409, "هذا الطلب ما يندفع كاش")
    if o.payment_status == "unpaid" and o.status == "delivered":
        # the customer can object only once it's recorded as paid, so recording it late doesn't use up their days
        o.objection_until = max(o.objection_until or utcnow(), _objection_end(o, utcnow()))
    o.payment_status = "paid"
    award_points_if_due(db, o)
    db.commit()
    return _view(db, o, p.role)


class CancelIn(BaseModel):
    reason: str = Field(default="", max_length=200)


@router.post("/{order_id}/cancel")
def cancel(order_id: int, body: CancelIn, p: Principal = Depends(current_principal),
           db: Session = Depends(get_db)):
    o = _load(db, order_id, p, change=True)
    if p.role == "partner" and o.status != "pending_confirm":
        raise HTTPException(409, "بعد ما قبلت الطلب ما تقدر تلغيه بنفسك. ارفع طلب إلغاء وفريق ترباس يراجعه")
    # the admin can also undo a job left halfway, e.g. by a suspended workshop, or the customer's money would stay stuck
    if o.status not in ("pending_confirm", "confirmed") and not (p.role == "admin" and o.status == "in_progress"):
        raise HTTPException(409, "ما يمديك تلغي بعد ما بدأ الشغل، كلم الورشة بالمحادثة")
    o.status, o.cancelled_by, o.cancel_reason = "cancelled", p.role, mask_contacts(body.reason.strip(), 200)
    undo_order(db, o)
    db.commit()
    return _view(db, o, p.role)


# ---------- fleet: the company manager approves big orders ----------
@router.post("/{order_id}/approval/{decision}")
def decide_approval(order_id: int, decision: Literal["approve", "reject"], bg: BackgroundTasks,
                    p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    o = _load(db, order_id, p, change=True)
    if db.get(User, p.id).company_role != "manager" or not _same_company(db, o, p.id):
        raise HTTPException(403, "الموافقة لمسؤول الشركة")
    if o.approval != "pending" or o.status != "pending_confirm":
        raise HTTPException(409, "الطلب ما ينتظر موافقة")
    if decision == "approve":
        o.approval = "approved"
        db.commit()
        _notify(bg, db, "partner", o.partner_id, "طلب جديد", f"#{o.id} · {o.title}", o.id)
    else:
        o.approval, o.status, o.cancelled_by, o.cancel_reason = "rejected", "cancelled", "customer", "رفضه مسؤول الشركة"
        undo_order(db, o)
        db.commit()
    return _view(db, o, "customer")


# ---------- after accepting: cancel requests and no-shows ----------
class CancelRequestIn(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


@router.post("/{order_id}/cancel-request", status_code=201)
def cancel_request(order_id: int, body: CancelRequestIn, p: Principal = Depends(require_partner),
                   db: Session = Depends(get_db)):
    """The workshop asks Terbas to cancel an accepted order. The customer isn't dropped without a review."""
    o = _load(db, order_id, p, change=True)
    if o.status not in ("confirmed", "in_progress"):
        raise HTTPException(409, "الطلب مو بحالة تحتاج طلب إلغاء")
    if db.scalar(select(CancelRequest.id).where(CancelRequest.order_id == o.id, CancelRequest.status == "pending")):
        raise HTTPException(409, "فيه طلب إلغاء ينتظر المراجعة")
    db.add(CancelRequest(order_id=o.id, partner_id=p.id, reason=mask_contacts(body.reason.strip(), 500)))
    db.commit()
    return _view(db, o, "partner")


@router.post("/{order_id}/no-show")
def mark_no_show(order_id: int, bg: BackgroundTasks, p: Principal = Depends(require_partner),
                 db: Session = Depends(get_db)):
    """The customer never came. Counts on the customer; repeated no-shows pause their ordering. So it can't be used
    minutes after accepting to drop an order without the cancel request, which would count on the workshop."""
    o = _load(db, order_id, p, change=True)
    if o.status != "confirmed":
        raise HTTPException(409, "عدم الحضور يكون لطلب مقبول وما بدأ شغله")
    if o.appointment_at and utcnow() < o.appointment_at:
        raise HTTPException(409, "ما جا موعده للحين")
    if o.delivery_option != "pickup" or o.tow:
        raise HTTPException(409, "هالطلب فيه توصيل، والعميل ما عليه يحضر. لو تبي تلغيه ارفع طلب إلغاء")
    wait = get_settings().no_show_wait_hours
    if o.confirmed_at and utcnow() < o.confirmed_at + timedelta(hours=wait):
        raise HTTPException(409, f"تقدر تسجل عدم الحضور بعد {wait:g} ساعة من قبول الطلب. لو تبي تلغيه الحين ارفع طلب إلغاء")
    o.status, o.cancelled_by, o.no_show, o.cancel_reason = "cancelled", "partner", True, "العميل ما حضر"
    undo_order(db, o)
    db.flush()
    apply_no_show_rule(db, db.get(User, o.user_id))
    db.commit()
    _notify(bg, db, "customer", o.user_id, "سجلت الورشة إنك ما حضرت", f"{o.title}. لو فيه خطأ كلم الدعم الفني.", o.id)
    return _view(db, o, "partner")


# ---------- invoice and photos ----------
@router.get("/{order_id}/invoice")
def get_invoice(order_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    o = _load(db, order_id, p)
    inv = issue_invoice(db, o)
    if not inv:
        raise HTTPException(404, "الفاتورة تطلع بعد التسليم والدفع")
    db.commit()
    return invoice_out(inv, o)


PHOTO_KINDS = ("old_before", "old_after", "new_before", "new_after")


def _needs_photos(db: Session, o: Order) -> bool:
    if not o.offer_id:
        return False
    off = db.get(Offer, o.offer_id)
    sd = off and db.get(ServiceDef, off.service_def_id)
    return bool(sd and sd.part_replacement)


def _missing_photos(db: Session, o: Order) -> list[str]:
    have = set(db.scalars(select(OrderPhoto.kind).where(OrderPhoto.order_id == o.id)))
    return [k for k in PHOTO_KINDS if k not in have]


@router.post("/{order_id}/photos/{kind}", status_code=201)
async def add_photo(order_id: int, kind: Literal["old_before", "old_after", "new_before", "new_after"], file: UploadFile,
                    p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    """Part replacement proof: old part on the car, old part off, new part before fitting, new part fitted.
    Taking one again replaces it. The customer and Terbas can see them."""
    o = _load(db, order_id, p)
    if o.status not in ("confirmed", "in_progress", "delivered"):
        raise HTTPException(409, "الصور تكون لطلب مقبول")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "الصورة أكبر من 2 ميجا")
    data, ext = prepare_image(data)
    if not ext:
        raise HTTPException(415, "الصورة لازم تكون JPG أو PNG أو WEBP")
    st = get_storage()
    old = db.scalar(select(OrderPhoto).where(OrderPhoto.order_id == o.id, OrderPhoto.kind == kind))
    if old and o.status == "delivered":
        raise HTTPException(409, "الطلب تسلّم، وصوره محفوظة للضمان وما تتغير")
    if old:
        db.delete(old)
    db.add(OrderPhoto(order_id=o.id, kind=kind, image_key=st.put(data, ext)))
    db.commit()
    return _view(db, o, "partner")


# ---------- chat ----------
class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=1000)


@router.get("/{order_id}/messages")
def messages(order_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    o = _load(db, order_id, p)
    return [{"id": m.id, "from": m.sender_role, "body": m.body, "at": m.created_at.isoformat()}
            for m in db.scalars(select(Message).where(Message.order_id == o.id).order_by(Message.id))]


@router.post("/{order_id}/messages", status_code=201)
def send_message(order_id: int, body: MessageIn, bg: BackgroundTasks, p: Principal = Depends(current_principal),
                 db: Session = Depends(get_db)):
    o = _load(db, order_id, p)
    if o.status == "cancelled":
        raise HTTPException(409, "الطلب ملغي")
    recent = db.scalar(select(func.count()).select_from(Message).where(
        Message.order_id == o.id, Message.sender_role == p.role, Message.created_at > utcnow() - timedelta(minutes=1)))
    if recent >= 20:
        raise HTTPException(429, "أرسلت رسائل كثير، انتظر شوي")
    m = Message(order_id=o.id, sender_role=p.role, body=mask_contacts(body.body.strip()))
    db.add(m)
    db.commit()
    if p.role == "customer":
        _notify(bg, db, "partner", o.partner_id, f"رسالة على طلب #{o.id}", m.body[:80], o.id)
    else:
        _notify(bg, db, "customer", o.user_id, "رسالة من مقدم الخدمة", m.body[:80], o.id)
    return {"id": m.id, "from": m.sender_role, "body": m.body, "at": m.created_at.isoformat()}


# ---------- reviews ----------
class ReviewIn(BaseModel):
    dealing: int = Field(ge=1, le=5)
    quality: int = Field(ge=1, le=5)
    timeliness: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=500)


@router.post("/{order_id}/review", status_code=201)
def review(order_id: int, body: ReviewIn, p: Principal = Depends(require_customer),
           db: Session = Depends(get_db)):
    o = _load(db, order_id, p, change=True)
    if o.status != "delivered" or o.payment_status != "paid":
        raise HTTPException(409, "التقييم يفتح بعد الدفع والتسليم")
    if db.scalar(select(Review.id).where(Review.order_id == o.id)):
        raise HTTPException(409, "قيّمت هذا الطلب من قبل")
    db.add(Review(order_id=o.id, partner_id=o.partner_id, user_id=p.id, dealing=body.dealing,
                  quality=body.quality, timeliness=body.timeliness, comment=mask_contacts(body.comment)))
    db.commit()
    return {"ok": True}


class WarrantyReviewIn(BaseModel):
    needed_warranty: bool
    honored: bool | None = None
    comment: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def _check(self):
        if self.needed_warranty and self.honored is None:
            raise ValueError("حدد هل التزمت الورشة بالضمان")
        return self


@router.post("/{order_id}/warranty-review", status_code=201)
def warranty_review(order_id: int, body: WarrantyReviewIn, p: Principal = Depends(require_customer),
                    db: Session = Depends(get_db)):
    o = _load(db, order_id, p, change=True)
    if not _warranty_review_open(db, o):
        raise HTTPException(409, "تقييم الضمان يفتح بعد ما تخلص مدة الضمان")
    db.add(WarrantyReview(order_id=o.id, partner_id=o.partner_id, needed_warranty=body.needed_warranty,
                          honored=body.honored if body.needed_warranty else None,
                          comment=mask_contacts(body.comment)))
    db.commit()
    return {"ok": True}


class ReportIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/{order_id}/report", status_code=201)
def report(order_id: int, body: ReportIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    """Report abuse in this order's chat or review. The admin reviews it."""
    o = _load(db, order_id, p)
    if p.role == "admin":
        raise HTTPException(403, "غير مصرح")
    db.add(Report(order_id=o.id, reporter_role=p.role, reporter_id=p.id, reason=body.reason.strip()))
    db.commit()
    return {"ok": True}


# ---------- add-ons: extra work/parts found during the job ----------
class AddonIn(BaseModel):
    kind: Literal["labor", "parts"]
    title: str = Field(min_length=2, max_length=120)
    price: float = Field(ge=0.01, le=100_000)
    reason: str = Field(default="", max_length=500)


def _recompute_total(o: Order) -> None:
    o.total = round(o.labor_price + o.parts_price + o.delivery_fee + o.tow_fee - o.points_discount, 2)


@router.post("/{order_id}/addons", status_code=201)
def propose_addon(order_id: int, body: AddonIn, bg: BackgroundTasks, p: Principal = Depends(require_partner),
                  db: Session = Depends(get_db)):
    o = _load(db, order_id, p, change=True)
    if o.status not in ("confirmed", "in_progress") or o.payment_status != "unpaid":
        raise HTTPException(409, "الإضافة تكون قبل التسليم والدفع")
    pending = db.scalar(select(func.count()).select_from(OrderAddon).where(
        OrderAddon.order_id == o.id, OrderAddon.status == "pending"))
    if pending >= 5:
        raise HTTPException(429, "فيه إضافات تنتظر رد العميل")
    a = OrderAddon(order_id=o.id, kind=body.kind, title=mask_contacts(body.title.strip(), 120), price=round(body.price, 2),
                   reason=mask_contacts(body.reason.strip()))
    db.add(a)
    db.commit()
    _notify(bg, db, "customer", o.user_id, "الورشة تطلب إضافة على طلبك", f"{a.title}: {a.price} ريال", o.id)
    return _view(db, o, "partner")


@router.post("/{order_id}/addons/{addon_id}/{decision}")
def decide_addon(order_id: int, addon_id: int, decision: Literal["accept", "reject"], bg: BackgroundTasks,
                 p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    o = _load(db, order_id, p, change=True)
    a = db.get(OrderAddon, addon_id, populate_existing=True)
    if not a or a.order_id != o.id:
        raise HTTPException(404, "غير موجود")
    if a.status != "pending" or o.status == "cancelled" or o.payment_status != "unpaid":
        raise HTTPException(409, "ما يمديك تغير هالإضافة الحين")
    if decision == "accept" and o.payment_method in ("wallet", "company"):
        lock_wallet(db, *order_wallet(o))  # before looking at the budget, so extras accepted together count each other
    if o.company_id and decision == "accept" and db.get(User, p.id).company_role != "manager":
        if _over_limits(db, db.get(Company, o.company_id), o.total + a.price, a.price):
            raise HTTPException(403, "الإضافة تتعدى حد الموافقة أو ميزانية الشهر، يوافق عليها مسؤول الشركة")
    a.status, a.decided_at = ("accepted" if decision == "accept" else "rejected"), utcnow()
    if a.status == "accepted" and o.payment_method in ("wallet", "company"):
        wallet_charge(db, o, a.price, "إضافة: " + a.title)
    if a.status == "accepted":
        if a.kind == "labor":
            o.labor_price = round(o.labor_price + a.price, 2)
        else:
            o.parts_price = round(o.parts_price + a.price, 2)
        _recompute_total(o)
    db.commit()
    _notify(bg, db, "partner", o.partner_id, "العميل " + ("وافق على" if a.status == "accepted" else "رفض") + " الإضافة",
            a.title, o.id)
    return _view(db, o, "customer")
