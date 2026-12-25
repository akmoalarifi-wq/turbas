"""Business rules shared by routers: tiers, points, ratings, partner views, chat masking."""
import math
import re
from datetime import timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import (
    Area, Car, Offer, Order, Partner, PointsEntry, Review, Reward, User, VehicleBrand, VehicleModel, WarrantyReview, utcnow,
)

# ---------- tiers & points ----------

def annual_spend(db: Session, user_id: int, exclude_order_id: int | None = None) -> float:
    since = utcnow() - timedelta(days=365)
    q = select(func.coalesce(func.sum(Order.total), 0)).where(
        Order.user_id == user_id, Order.status == "delivered", Order.payment_status == "paid",
        Order.delivered_at >= since,
    )
    if exclude_order_id:
        q = q.where(Order.id != exclude_order_id)
    return float(db.scalar(q) or 0)


def tier_for(spend: float) -> dict:
    s = get_settings()
    if spend >= s.tier_platinum_min:
        return {"tier": "platinum", "tier_name": "بلاتيني", "bonus": s.tier_platinum_bonus, "next_at": None}
    if spend >= s.tier_silver_min:
        return {"tier": "silver", "tier_name": "فضي", "bonus": s.tier_silver_bonus, "next_at": s.tier_platinum_min}
    return {"tier": "normal", "tier_name": "عادي", "bonus": 0.0, "next_at": s.tier_silver_min}


def expire_points(db: Session, user_id: int) -> None:
    """Points expire two years after they're earned. Spending uses the oldest points first,
    so whatever is left of a lot older than two years is written off (it stays in the fund)."""
    from .models import PointsEntry
    s = get_settings()
    rows = db.scalars(select(PointsEntry).where(PointsEntry.user_id == user_id).order_by(PointsEntry.created_at,
                                                                                         PointsEntry.id)).all()
    used = sum(-e.points for e in rows if e.points < 0)
    cutoff = utcnow() - timedelta(days=s.points_expire_days)
    expired = 0
    for e in rows:
        if e.points <= 0:
            continue
        take = min(used, e.points)
        used -= take
        left = e.points - take
        if left > 0 and e.created_at < cutoff:
            expired += left
    if expired:
        db.add(PointsEntry(user_id=user_id, points=-expired, kind="expire", reason="انتهت صلاحية نقاط"))
        db.flush()


def points_balance(db: Session, user_id: int) -> int:
    expire_points(db, user_id)
    return int(db.scalar(select(func.coalesce(func.sum(PointsEntry.points), 0)).where(
        PointsEntry.user_id == user_id)) or 0)


def next_expiry(db: Session, user_id: int) -> dict | None:
    """The soonest points to expire and when, so the app can remind the customer."""
    s = get_settings()
    rows = db.scalars(select(PointsEntry).where(PointsEntry.user_id == user_id).order_by(PointsEntry.created_at,
                                                                                         PointsEntry.id)).all()
    used = sum(-e.points for e in rows if e.points < 0)
    for e in rows:
        if e.points <= 0:
            continue
        take = min(used, e.points)
        used -= take
        if e.points - take > 0:
            return {"points": e.points - take, "on": (e.created_at + timedelta(days=s.points_expire_days)).date().isoformat()}
    return None


RATE_KEYS = {
    "commission_workshop": "عمولة ترباس على الورش",
    "loyalty_workshop": "نقاط الولاء من الورش",
    "commission_parts_commercial": "عمولة ترباس على القطع التجارية",
    "commission_genuine": "عمولة ترباس على القطع الأصلية والكفرات والبطاريات والزيوت",
    "loyalty_shop": "نقاط الولاء من المحلات",
}


def rates(db: Session) -> dict[str, float]:
    from .models import RateSetting
    s = get_settings()
    out = {"commission_workshop": s.commission_workshop, "loyalty_workshop": s.loyalty_rate_workshop,
           "commission_parts_commercial": s.commission_parts_commercial, "commission_genuine": s.commission_genuine,
           "loyalty_shop": s.loyalty_shop}
    for r in db.scalars(select(RateSetting)):
        if r.key in out:
            out[r.key] = r.value
    return out


def order_rates(db: Session, partner_kind: str, product=None) -> tuple[float, float]:
    """(Terbas commission, loyalty fund share) for a new order.
    Workshops: 15% + 5%. Commercial parts: 10% + 2%. Genuine parts, tires, batteries, oils: 6% + 2%."""
    r = rates(db)
    if partner_kind == "workshop":
        return r["commission_workshop"], r["loyalty_workshop"]
    genuine = partner_kind != "parts" or (product is not None and (product.grade or "").strip() == "أصلي")
    return (r["commission_genuine"] if genuine else r["commission_parts_commercial"]), r["loyalty_shop"]


def point_value() -> float:
    """SAR in the loyalty fund behind each point. Points are earned in proportion to what an order pays into
    the fund (tier bonus points are paid in by Terbas), so the fund can always pay what customers redeem."""
    return get_settings().point_value_sar


def redemption_points(db: Session, reward: Reward, labor_price: float) -> int:
    """Points needed to get this labor free: never less than the fund's half is worth."""
    payout = labor_price * get_settings().redemption_platform_share
    return max(reward.points_cost, math.ceil(payout / point_value() - 1e-9))


def award_points_if_due(db: Session, order: Order) -> int:
    """Points are earned once, when an order is delivered AND paid, in proportion to what it paid into the fund:
    1 point per SAR at the workshops' 5%, 1 per 2.5 SAR at the shops' 2%. Tier bonus points come on top,
    paid into the fund from Terbas's commission."""
    if order.points_awarded or order.status != "delivered" or order.payment_status != "paid":
        return 0
    order.points_awarded = True
    if order.loyalty_rate <= 0:
        return 0
    base = math.floor(order.total * order.loyalty_rate / point_value() + 1e-9)
    if base <= 0:
        return 0
    db.add(PointsEntry(user_id=order.user_id, points=base, kind="earn", reason="طلب مكتمل", order_id=order.id))
    bonus = math.floor(base * tier_for(annual_spend(db, order.user_id, exclude_order_id=order.id))["bonus"] + 1e-9)
    if bonus > 0:
        db.add(PointsEntry(user_id=order.user_id, points=bonus, kind="bonus", reason="مكافأة الفئة", order_id=order.id))
    return base + bonus


def reward_for(db: Session, service_def_id: int, brand_id: int) -> Reward | None:
    """Brand-specific reward price first, then the default one."""
    r = db.scalar(select(Reward).where(Reward.service_def_id == service_def_id, Reward.brand_id == brand_id,
                                       Reward.active.is_(True)))
    return r or db.scalar(select(Reward).where(Reward.service_def_id == service_def_id,
                                               Reward.brand_id.is_(None), Reward.active.is_(True)))


# ---------- ratings & the partner card customers see ----------

def partner_ratings(db: Session, partner_ids: list[int]) -> dict[int, dict]:
    out = {pid: {"app_rating": None, "reviews": 0, "warranty_honored_pct": None} for pid in partner_ids}
    if not partner_ids:
        return out
    rows = db.execute(select(
        Review.partner_id, func.count(),
        func.avg((Review.dealing + Review.quality + Review.timeliness) / 3.0),
    ).where(Review.partner_id.in_(partner_ids)).group_by(Review.partner_id)).all()
    for pid, n, avg in rows:
        out[pid]["reviews"] = n
        out[pid]["app_rating"] = round(float(avg), 2) if avg is not None else None
    wrows = db.execute(select(
        WarrantyReview.partner_id, func.count(),
        func.sum(case((WarrantyReview.honored.is_(True), 1), else_=0)),
    ).where(WarrantyReview.partner_id.in_(partner_ids), WarrantyReview.needed_warranty.is_(True))
        .group_by(WarrantyReview.partner_id)).all()
    for pid, n, honored in wrows:
        if n:
            out[pid]["warranty_honored_pct"] = round(100 * float(honored or 0) / n)
    # cancelling after accepting or finishing late pulls the shown rating down
    for pid, r in partner_reliability(db, partner_ids).items():
        out[pid]["commitment_pct"] = r["commitment_pct"]
        if out[pid]["app_rating"] is not None and r["commitment_pct"] is not None:
            out[pid]["app_rating"] = round(out[pid]["app_rating"] * r["commitment_pct"] / 100, 2)
    return out


def public_partner(p: Partner, area_names: dict[int, str], ratings: dict) -> dict:
    """What a customer may see. Never the legal name or phone."""
    r = ratings.get(p.id, {})
    return {
        "code": p.code, "kind": p.kind, "area": area_names.get(p.area_id, ""),
        "google_rating": p.google_rating, "app_rating": r.get("app_rating"),
        "reviews": r.get("reviews", 0), "warranty_honored_pct": r.get("warranty_honored_pct"),
        "commitment_pct": r.get("commitment_pct"),
    }


def area_names(db: Session) -> dict[int, str]:
    return {a.id: a.name for a in db.scalars(select(Area))}


def commission_for(kind: str) -> float:  # kept for old callers; new orders use order_rates
    s = get_settings()
    return s.commission_workshop if kind == "workshop" else s.commission_shop


def car_summary(db: Session, car: Car) -> str:
    b = db.get(VehicleBrand, car.brand_id)
    m = db.get(VehicleModel, car.model_id)
    return f"{b.name_ar if b else ''} {m.name_ar if m else ''} {car.year} · {car.cylinders} سلندر"


# ---------- chat ----------
_PHONE_RE = re.compile(r"(?:\+|00)?\s*(?:966|0)?\s*5(?:[\s\-]?\d){8}")
_LINK_RE = re.compile(r"(?:https?://|wa\.me/|www\.)\S+", re.I)


def mask_contacts(text: str) -> str:
    """Hide phone numbers and links so customers and partners don't take the deal off the app."""
    text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    text = _PHONE_RE.sub("[رقم محجوب]", text)
    return _LINK_RE.sub("[رابط محجوب]", text)


# ---------- prices that depend on the car ----------
def offer_fit(o, brand_id=None, model_id=None, group=None, cylinders=None, fuel=None) -> int | None:
    """How specifically an offer matches a car (higher wins), or None if it doesn't fit.
    A workshop can price a service for all cars, a car group, a make or one model."""
    if o.fits_model_id and o.fits_model_id != model_id:
        return None
    if o.fits_brand_id and o.fits_brand_id != brand_id:
        return None
    if o.fits_group and o.fits_group != group:
        return None
    if o.fits_cylinders is not None and cylinders is not None and o.fits_cylinders != cylinders:
        return None
    if o.fits_fuel and fuel and o.fits_fuel != fuel:
        return None
    return (8 if o.fits_model_id else 0) + (4 if o.fits_brand_id else 0) + (2 if o.fits_group else 0) + \
        (1 if (o.fits_cylinders is not None or o.fits_fuel) else 0)


def brand_group(db: Session, brand_id: int | None) -> str | None:
    b = brand_id and db.get(VehicleBrand, brand_id)
    return (b.group or None) if b else None


def best_offer_for_car(db: Session, partner_id: int, service_def_id: int, car) -> "Offer | None":
    rows = db.scalars(select(Offer).where(Offer.partner_id == partner_id, Offer.service_def_id == service_def_id,
                                          Offer.active.is_(True))).all()
    g = brand_group(db, car.brand_id)
    scored = [(offer_fit(o, car.brand_id, car.model_id, g, car.cylinders, car.fuel), o) for o in rows]
    scored = [(sc, o) for sc, o in scored if sc is not None]
    return max(scored, key=lambda t: (t[0], -t[1].id))[1] if scored else None


def loyalty_fund(db: Session) -> dict:
    from .models import Redemption
    from .models import PointsEntry
    paid = select(Order).where(Order.status == "delivered", Order.payment_status == "paid").subquery()
    from_partners = float(db.scalar(select(func.coalesce(func.sum(paid.c.total * paid.c.loyalty_rate), 0))) or 0)
    bonus_pts = int(db.scalar(select(func.coalesce(func.sum(PointsEntry.points), 0)).where(PointsEntry.kind == "bonus")) or 0)
    from_terbas = bonus_pts * point_value()  # tier bonus points, paid in by Terbas
    inflow = from_partners + from_terbas
    payouts = float(db.scalar(select(func.coalesce(func.sum(Redemption.platform_payout), 0)).join(
        Order, Order.id == Redemption.order_id).where(Order.status == "delivered")) or 0)
    return {"inflow": round(inflow, 2), "from_partners": round(from_partners, 2), "from_terbas_bonus": round(from_terbas, 2),
            "payouts": round(payouts, 2), "balance": round(inflow - payouts, 2)}


# ---------- reliability: cancellations after accepting, late jobs, no-shows ----------
def partner_reliability(db: Session, partner_ids: list[int]) -> dict[int, dict]:
    from .models import CancelRequest
    out = {pid: {"done": 0, "late": 0, "cancelled_after_accept": 0} for pid in partner_ids}
    if not partner_ids:
        return out
    for o in db.scalars(select(Order).where(Order.partner_id.in_(partner_ids), Order.status == "delivered")):
        r = out[o.partner_id]
        r["done"] += 1
        if o.confirmed_at and o.delivered_at and o.duration_days and \
                (o.delivered_at - o.confirmed_at) > timedelta(days=o.duration_days + 1):
            r["late"] += 1
    for pid, n in db.execute(select(CancelRequest.partner_id, func.count()).where(
            CancelRequest.partner_id.in_(partner_ids), CancelRequest.status == "approved").group_by(CancelRequest.partner_id)):
        out[pid]["cancelled_after_accept"] = n
    for r in out.values():
        total = r["done"] + r["cancelled_after_accept"]
        r["commitment_pct"] = round(100 * (r["done"] - r["late"]) / total) if total else None
    return out


def no_shows(db: Session, user_id: int) -> int:
    s = get_settings()
    since = utcnow() - timedelta(days=s.no_show_window_days)
    return int(db.scalar(select(func.count()).select_from(Order).where(
        Order.user_id == user_id, Order.no_show.is_(True), Order.updated_at >= since)) or 0)


def apply_no_show_rule(db: Session, user: User) -> None:
    s = get_settings()
    if no_shows(db, user.id) >= s.no_show_limit:
        user.suspended_until = utcnow() + timedelta(days=s.no_show_suspend_days)
