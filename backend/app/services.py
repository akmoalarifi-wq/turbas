"""Business rules shared by routers: tiers, points, ratings, partner views, chat masking."""
import math
import re
import unicodedata
from datetime import timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import (
    Area, Car, Offer, Order, Partner, PointsEntry, Review, Reward, User, VehicleBrand, VehicleModel, WarrantyReview, utcnow,
)

# ---------- tiers & points ----------

LOCK = {"key_share": True}  # row lock for rows other tables point at (doesn't block inserting those)


def annual_spend(db: Session, user_id: int, exclude_order_id: int | None = None) -> float:
    """Their own spending; what they order for a company is the company's."""
    since = utcnow() - timedelta(days=365)
    q = select(func.coalesce(func.sum(Order.total), 0)).where(
        Order.user_id == user_id, Order.status == "delivered", Order.payment_status == "paid",
        Order.delivered_at >= since, Order.company_id.is_(None),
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


def _points_used(rows) -> int:
    """Points spent and not given back. A cancelled redemption un-spends the same old points, so booking and cancelling
    can't turn points about to expire into new ones."""
    return max(0, sum(-e.points for e in rows if e.points < 0) - sum(e.points for e in rows if e.kind == "refund"))


def expire_points(db: Session, user_id: int) -> None:
    """Points expire two years after they're earned. Spending uses the oldest points first,
    so whatever is left of a lot older than two years is written off (it stays in the fund)."""
    from .models import PointsEntry
    s = get_settings()
    rows = db.scalars(select(PointsEntry).where(PointsEntry.user_id == user_id).order_by(PointsEntry.created_at,
                                                                                         PointsEntry.id)).all()
    used = _points_used(rows)
    cutoff = utcnow() - timedelta(days=s.points_expire_days)
    expired = 0
    for e in rows:
        if e.points <= 0 or e.kind == "refund":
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
    used = _points_used(rows)
    for e in rows:
        if e.points <= 0 or e.kind == "refund":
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
    "wallet_bonus": "هدية شحن الأفراد (أقل من الحد أو طرق ثانية)",
    "wallet_bonus_company": "هدية شحن الشركات (أقل من الحد أو طرق ثانية)",
    "wallet_bonus_transfer": "هدية الشحن بالتحويل البنكي أو سداد من الحد وفوق",
    "topup_bonus_min": "الحد: أقل مبلغ لهدية التحويل وسداد",
    "tow_fee": "سعر السطحة روحة على العميل",
    "tow_driver_share": "منها لسواق السطحة (روحة)",
    "tow_fee_round": "سعر السطحة روحة ورجعة على العميل",
    "tow_driver_share_round": "منها لسواق السطحة (روحة ورجعة)",
    "tow_fee_hyd": "سعر السطحة الهيدروليك روحة على العميل",
    "tow_driver_share_hyd": "منها لسواق السطحة الهيدروليك (روحة)",
    "tow_fee_hyd_round": "سعر السطحة الهيدروليك روحة ورجعة على العميل",
    "tow_driver_share_hyd_round": "منها لسواق السطحة الهيدروليك (روحة ورجعة)",
    "tow_max_km": "السعر يغطي لين هالمسافة",
    "fraud_penalty": "غرامة غش القطع الأصلية لكل حالة",
}
RATE_MAX = {"wallet_bonus": 3, "wallet_bonus_company": 3, "wallet_bonus_transfer": 3}
TOW_KEYS = {  # (truck, trip): (what the customer pays, the driver's part)
    ("regular", "one_way"): ("tow_fee", "tow_driver_share"), ("regular", "round"): ("tow_fee_round", "tow_driver_share_round"),
    ("hydraulic", "one_way"): ("tow_fee_hyd", "tow_driver_share_hyd"),
    ("hydraulic", "round"): ("tow_fee_hyd_round", "tow_driver_share_hyd_round"),
}
SAR_KEYS = {"topup_bonus_min", "tow_max_km", "fraud_penalty"} | {k for pair in TOW_KEYS.values() for k in pair}  # stored as is, not as a rate
UNITS = {"tow_max_km": "km"}  # the rest of SAR_KEYS are riyals


def rates(db: Session) -> dict[str, float]:
    from .models import RateSetting
    s = get_settings()
    out = {"commission_workshop": s.commission_workshop, "loyalty_workshop": s.loyalty_rate_workshop,
           "commission_parts_commercial": s.commission_parts_commercial, "commission_genuine": s.commission_genuine,
           "loyalty_shop": s.loyalty_shop, "wallet_bonus": s.wallet_bonus, "wallet_bonus_company": s.wallet_bonus_company,
           "wallet_bonus_transfer": s.wallet_bonus_transfer,
           "topup_bonus_min": s.topup_bonus_min, "tow_fee": s.tow_fee, "tow_driver_share": s.tow_driver_share,
           "tow_fee_round": s.tow_fee_round, "tow_driver_share_round": s.tow_driver_share_round,
           "tow_fee_hyd": s.tow_fee_hyd, "tow_driver_share_hyd": s.tow_driver_share_hyd,
           "tow_fee_hyd_round": s.tow_fee_hyd_round, "tow_driver_share_hyd_round": s.tow_driver_share_hyd_round,
           "tow_max_km": s.tow_max_km, "fraud_penalty": s.fraud_penalty}
    for r in db.scalars(select(RateSetting)):
        if r.key in out:
            out[r.key] = r.value
    return out


def is_genuine(grade: str | None) -> bool:
    """أصلي however it's typed: اصلي، أصلى..."""
    g = re.sub("[أإآ]", "ا", (grade or "").strip()).replace("ى", "ي")
    return g == "اصلي"


def genuine_left(db: Session, product) -> int:
    """How many of this part the shop can still sell as genuine: what approved dealer invoices cover, less what it
    already sold as genuine. No terms accepted, no approved invoice: nothing."""
    from .models import GenuineInvoice, Partner
    if product is None or product.kind != "parts" or not is_genuine(product.grade):
        return 0
    pt = db.get(Partner, product.partner_id)
    if not pt or not pt.genuine_terms_at:
        return 0
    bought = db.scalar(select(func.coalesce(func.sum(GenuineInvoice.quantity), 0)).where(
        GenuineInvoice.product_id == product.id, GenuineInvoice.status == "approved")) or 0
    sold = db.scalar(select(func.coalesce(func.sum(Order.quantity), 0)).where(
        Order.product_id == product.id, Order.genuine.is_(True), Order.status.not_in(("cancelled", "refunded")))) or 0
    return max(0, int(bought) - int(sold))


def shown_grade(db: Session, product) -> str:
    """A part listed as genuine shows as commercial until a dealer invoice backs it, and once that quantity is sold."""
    if product.kind == "parts" and is_genuine(product.grade) and genuine_left(db, product) <= 0:
        return "تجاري"
    return product.grade


def order_rates(db: Session, partner_kind: str, product=None, quantity: int = 1) -> tuple[float, float, bool]:
    """(Terbas commission, loyalty fund share, sold as genuine) for a new order.
    Workshops: 15% + 5%. Commercial parts: 10% + 2%. Genuine parts, tires, batteries, oils: 6% + 2%.
    Goes by what is sold, not by who sells it: a tire shop listing commercial parts pays the commercial rate.
    A part counts as genuine only while an approved dealer invoice covers the quantity."""
    r = rates(db)
    if partner_kind == "workshop":
        return r["commission_workshop"], r["loyalty_workshop"], False
    genuine_part = product is not None and product.kind == "parts" and genuine_left(db, product) >= quantity
    low_rate = product is not None and (product.kind != "parts" or genuine_part)
    return (r["commission_genuine"] if low_rate else r["commission_parts_commercial"]), r["loyalty_shop"], genuine_part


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
    if order.loyalty_rate <= 0 or order.company_id:  # fleets get the top-up bonus instead; staff don't collect points
        return 0
    base = math.floor(partner_base(order) * order.loyalty_rate / point_value() + 1e-9)
    if base <= 0:
        return 0
    db.add(PointsEntry(user_id=order.user_id, points=base, kind="earn", reason="طلب مكتمل", order_id=order.id))
    bonus = math.floor(base * tier_for(annual_spend(db, order.user_id, exclude_order_id=order.id))["bonus"] + 1e-9)
    if bonus > 0:
        db.add(PointsEntry(user_id=order.user_id, points=bonus, kind="bonus", reason="مكافأة الفئة", order_id=order.id))
    return base + bonus


def take_points_back(db: Session, order: Order) -> None:
    """The payment was returned after the order earned points: the points go back too."""
    earned = int(db.scalar(select(func.coalesce(func.sum(PointsEntry.points), 0)).where(
        PointsEntry.order_id == order.id, PointsEntry.kind.in_(("earn", "bonus", "revoke")))) or 0)
    if earned > 0:
        db.add(PointsEntry(user_id=order.user_id, points=-earned, kind="revoke", reason="رجع مبلغ الطلب", order_id=order.id))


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
    b = db.get(VehicleBrand, car.brand_id) if car.brand_id else None
    m = db.get(VehicleModel, car.model_id) if car.model_id else None
    make = b.name_ar if b else car.custom_make
    model = m.name_ar if m else car.custom_model
    return f"{make} {model} {car.year} · {car.cylinders} سلندر"


def car_generation(db: Session, car: Car):
    """The car's generation: the one picked, or the one its year falls in."""
    from .models import VehicleGeneration
    if car.generation_id:
        return db.get(VehicleGeneration, car.generation_id)
    if not car.model_id:
        return None
    return db.scalar(select(VehicleGeneration).where(VehicleGeneration.model_id == car.model_id,
                                                     VehicleGeneration.year_from <= car.year,
                                                     VehicleGeneration.year_to >= car.year).limit(1))


def car_fit(db: Session, car: Car) -> dict:
    """What we know fits this car, with sources. An unlisted car, or one whose sizes we haven't confirmed, gets
    empty values: the app then says so and doesn't pretend a part fits."""
    g = car_generation(db, car)
    sizes = [x for x in (g.tire_sizes.split(",") if g and g.tire_sizes else []) if x]
    confirmed = bool(g and (g.battery_group or g.battery_ah) and g.battery_source)
    return {"listed": bool(car.model_id), "generation_id": g.id if g else None,
            "battery_group": g.battery_group if confirmed else "",
            "battery_ah": g.battery_ah if confirmed else car.battery_ah,
            "battery_confirmed": confirmed, "battery_from_owner": not confirmed and bool(car.battery_ah),
            "tire_sizes": sizes, "tire_confirmed": bool(sizes and g.tire_source)}


# ---------- chat ----------
_SEP = r"[\s\-._*,،()|\u200b-\u200f\u2060\ufeff]{0,3}"  # what people put between digits to get a number through
_DATE = r"(?!0?5[\-.]\d{1,2}[\-.](?:20)?\d{2}(?!\d))"  # 5-12-2026 isn't a phone number
_PHONE_RE = re.compile(
    rf"(?<!\d){_DATE}(?:(?:\+|00){_SEP})?(?:9{_SEP}6{_SEP}6{_SEP}0?|0){_SEP}5(?:{_SEP}\d){{8}}(?!\d)"  # 05..., 9665...
    r"|(?<!\d)5\d{8}(?!\d)|(?<!\d)5\d[\s\-]\d{3}[\s\-]\d{4}(?!\d)"  # 5XXXXXXXX, 5X XXX XXXX
    r"|(?<!\d)(?:9200\d{5}|800\d{7}|01[1-7]\d{7})(?!\d)")  # company numbers and landlines
_LINK_RE = re.compile(
    r"\S+@\S+\.\S+|(?:https?://|wa\.me|t\.me|www\.)\S*"
    r"|(?<![\w.])[a-z0-9][a-z0-9\-]*(?:\.[a-z0-9\-]+)*\.(?:com|net|org|sa|me|io|co|app|link|store|shop)\b(?:/\S*)?", re.I)


def _latin_digits(text: str) -> str:
    return "".join(str(unicodedata.digit(ch)) if ch.isdigit() and not ch.isascii() and unicodedata.category(ch) == "Nd" else ch
                   for ch in text)


def mask_contacts(text: str, limit: int | None = None) -> str:
    """Hide phone numbers and links so customers and partners don't take the deal off the app.
    limit: the column's size (hiding can make the text a little longer)."""
    text = _LINK_RE.sub("[رابط محجوب]", _latin_digits(text))
    return _PHONE_RE.sub("[رقم محجوب]", text)[:limit]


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
    from_partners = float(db.scalar(select(func.coalesce(func.sum((paid.c.total - paid.c.tow_fee) * paid.c.loyalty_rate), 0))) or 0)
    bonus_pts = int(db.scalar(select(func.coalesce(func.sum(PointsEntry.points), 0)).outerjoin(
        Order, Order.id == PointsEntry.order_id).where(PointsEntry.kind == "bonus",
                                                       (Order.status.is_(None)) | (Order.status != "refunded"))) or 0)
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


# ---------- wallet ----------
def wallet_parts(db: Session, owner_type: str, owner_id: int) -> tuple[float, float]:
    """(cash, gift). Cash can be withdrawn; the gift is Terbas's top-up bonus, for orders only."""
    from .models import WalletEntry
    rows = dict(db.execute(select(WalletEntry.bucket, func.coalesce(func.sum(WalletEntry.amount), 0)).where(
        WalletEntry.owner_type == owner_type, WalletEntry.owner_id == owner_id).group_by(WalletEntry.bucket)).all())
    return round(float(rows.get("cash", 0)), 2), round(float(rows.get("gift", 0)), 2)


def wallet_balance(db: Session, owner_type: str, owner_id: int) -> float:
    from .models import WalletEntry
    return round(float(db.scalar(select(func.coalesce(func.sum(WalletEntry.amount), 0)).where(
        WalletEntry.owner_type == owner_type, WalletEntry.owner_id == owner_id)) or 0), 2)


# ---------- maintenance history: what each car cost, by system ----------
def maintenance_summary(db: Session, cars: list[Car]) -> dict:
    """Totals per car and per system (engine, brakes, tires...) from delivered orders, plus a timeline."""
    from .models import Category, Offer, ServiceDef
    kind_names = {"parts": "قطع غيار", "tires": "كفرات", "batteries": "بطاريات", "oils": "زيوت"}
    car_ids = [c.id for c in cars]
    orders = db.scalars(select(Order).where(Order.car_id.in_(car_ids), Order.status == "delivered")
                        .order_by(Order.delivered_at.desc())).all() if car_ids else []
    per_car = {c.id: {"car_id": c.id, "label": car_summary(db, c), "plate": c.plate, "total": 0.0, "count": 0,
                      "last_at": None} for c in cars}
    per_system: dict[str, float] = {}
    timeline = []
    for o in orders:
        system = "أخرى"
        if o.offer_id:
            off = db.get(Offer, o.offer_id)
            sd = off and db.get(ServiceDef, off.service_def_id)
            cat = sd and db.get(Category, sd.category_id)
            root = cat and (db.get(Category, cat.parent_id) if cat.parent_id else cat)
            system = root.name if root else system
        elif o.product_id:
            from .models import Product
            pr = db.get(Product, o.product_id)
            system = kind_names.get(pr.kind, system) if pr else system
        cost = round(o.total + o.points_discount, 2)  # what the job was worth, even if points covered labor
        r = per_car[o.car_id]
        r["total"] = round(r["total"] + cost, 2)
        r["count"] += 1
        r["last_at"] = r["last_at"] or (o.delivered_at and o.delivered_at.isoformat())
        per_system[system] = round(per_system.get(system, 0) + cost, 2)
        timeline.append({"order_id": o.id, "car_id": o.car_id, "title": o.title, "system": system, "paid": o.total,
                         "cost": cost, "at": o.delivered_at and o.delivered_at.isoformat()})
    return {"cars": sorted(per_car.values(), key=lambda r: -r["total"]),
            "systems": sorted([{"name": k, "total": v} for k, v in per_system.items()], key=lambda r: -r["total"]),
            "total": round(sum(r["total"] for r in per_car.values()), 2), "timeline": timeline[:100]}


def car_owner_ok(db: Session, car: Car | None, user_id: int) -> bool:
    """A person's own cars, or for a fleet member, the company's cars."""
    if not car:
        return False
    if car.company_id:
        u = db.get(User, user_id)
        return bool(u and u.company_id == car.company_id)
    return car.user_id == user_id


def wallet_owner(db: Session, user_id: int) -> tuple[str, int]:
    u = db.get(User, user_id)
    return ("company", u.company_id) if u and u.company_id else ("user", user_id)


def order_wallet(o: Order) -> tuple[str, int]:
    """Whose wallet an order is paid from. Fixed when it's made: joining or leaving a company later never moves an
    order's cost from one wallet to another."""
    return ("company", o.company_id) if o.company_id else ("user", o.user_id)


def lock_wallet(db: Session, owner_type: str, owner_id: int) -> None:
    """Row lock on the wallet's owner, so two orders or a withdrawal at the same moment can't both pass the balance check.
    Locks are always taken in the same order (order, user, company, product), so two requests never wait on each other."""
    from .models import Company
    db.get(Company if owner_type == "company" else User, owner_id, with_for_update=LOCK)


def _take(lots: list, amount: float, lifo: bool) -> list:
    """Take cash out of the top-up lots, oldest first (spending) or newest first (withdrawing). Returns (lot, amount)."""
    taken, left = [], amount
    order = range(len(lots) - 1, -1, -1) if lifo else range(len(lots))
    for i in order:
        if left <= 1e-9:
            break
        part = min(left, lots[i][0])
        if part > 0:
            lots[i][0] -= part
            taken.append((i, part))
            left -= part
    return taken


def _restore(lots: list, used: list, amount: float) -> float:
    """Put cash back into the lots it came from (the last taken first). Returns what didn't fit."""
    left = amount
    while used and left > 1e-9:
        i, part = used[-1]
        back = min(part, left)
        lots[i][0] += back
        left -= back
        if back >= part - 1e-9:
            used.pop()
        else:
            used[-1] = (i, part - back)
    return left


def gift_book(db: Session, owner_type: str, owner_id: int, withdraw_now: float = 0.0) -> dict:
    """Where a wallet's top-up gift stands, worked out from its whole history.

    Each top-up's cash is a lot that carries its gift rate (3% by transfer or SADAD from 500, otherwise 1% or 2%).
    Orders spend the oldest cash first; a withdrawal takes the newest. A withdrawal of X takes back only the gift that
    came with X, at its lot's rate; the gift of cash really spent stays, for orders only. So top up 5000 (+150) and
    withdraw 2000: 60 goes, 90 stays. Spend 2500 and withdraw 2500: 75 goes, 75 stays.

    entitled: the gift that still belongs to them; owed: gift used beyond that (it comes off the cash on a withdrawal);
    withdraw_now: price a withdrawal of this much as if it happened next."""
    from .models import WalletEntry
    rows = db.scalars(select(WalletEntry).where(WalletEntry.owner_type == owner_type, WalletEntry.owner_id == owner_id)
                      .order_by(WalletEntry.id)).all()
    bonus_of: dict = {}
    for k, e in enumerate(rows):  # which gift came with which top-up
        if e.kind == "bonus":
            key = e.ref_id if e.ref_id is not None else ("row", k - 1)
            bonus_of[key] = bonus_of.get(key, 0.0) + e.amount
    lots: list = []  # [cash left, gift rate]
    used: dict = {}
    basis: dict = {}  # gift taken back per withdrawal
    granted = gift_spent = ledger_gift = taken = cash = 0.0
    for k, e in enumerate(rows):
        if e.bucket == "gift":
            ledger_gift += e.amount
            if e.kind == "bonus":
                granted += e.amount
            elif e.kind in ("spend", "refund"):
                gift_spent -= e.amount
            continue
        cash += e.amount
        if e.kind == "clawback":
            taken -= e.amount
        if e.kind == "topup" and e.amount > 0:
            g = bonus_of.get(e.ref_id if e.ref_id is not None else ("row", k), 0.0)
            lots.append([e.amount, g / e.amount])
        elif e.kind == "spend" and e.amount < 0:
            used.setdefault(("o", e.order_id), []).extend(_take(lots, -e.amount, lifo=False))
        elif e.kind == "refund" and e.amount > 0 and e.order_id is not None:
            rest = _restore(lots, used.get(("o", e.order_id), []), e.amount)
            if rest > 1e-9:
                lots.append([rest, 0.0])
        elif e.kind in ("withdraw", "clawback") and e.amount < 0:
            got = _take(lots, -e.amount, lifo=True)
            used.setdefault((e.kind, e.ref_id), []).extend(got)
            if e.kind == "withdraw":
                basis[e.ref_id] = basis.get(e.ref_id, 0.0) + sum(part * lots[i][1] for i, part in got)
        elif e.kind in ("withdraw", "clawback") and e.amount > 0 and e.ref_id is not None and (e.kind, e.ref_id) in used:
            rest = _restore(lots, used[(e.kind, e.ref_id)], e.amount)  # a withdrawal turned down
            if e.kind == "withdraw":
                basis[e.ref_id] = 0.0
            if rest > 1e-9:
                lots.append([rest, 0.0])
        elif e.amount > 0:
            lots.append([e.amount, 0.0])  # cash with no gift on it (an objection refund, a company payment...)
        elif e.amount < 0:
            _take(lots, -e.amount, lifo=True)
    now_basis = sum(part * lots[i][1] for i, part in _take([list(x) for x in lots], withdraw_now, lifo=True)) if withdraw_now else 0.0
    entitled = granted - sum(basis.values()) - now_basis
    desired = entitled - gift_spent
    return {"cash": round(cash, 2), "gift": round(ledger_gift, 2), "entitled": round(entitled, 2),
            "keep_gift": round(max(desired, 0.0), 2), "owed": round(max(0.0, -desired), 2), "taken": round(taken, 2)}


def withdrawal_quote(db: Session, owner_type: str, owner_id: int, amount: float) -> dict:
    """What a withdrawal of this much does: the gift that goes with it, and any gift used beyond what's theirs,
    which comes off the cash. ok: there's enough cash for both."""
    b = gift_book(db, owner_type, owner_id, withdraw_now=amount)
    clawback = round(max(0.0, b["owed"] - b["taken"]), 2)
    forfeit = round(max(0.0, b["gift"] - b["keep_gift"]), 2)
    return {"ok": amount + clawback <= b["cash"] + 1e-9, "clawback": clawback, "forfeit": forfeit,
            "gift_after": round(b["gift"] - forfeit, 2)}


def withdrawable(db: Session, owner_type: str, owner_id: int) -> float:
    """The most they can take out now."""
    cash = gift_book(db, owner_type, owner_id)["cash"]
    if cash <= 0:
        return 0.0
    if withdrawal_quote(db, owner_type, owner_id, cash)["ok"]:
        return round(cash, 2)
    lo, hi = 0.0, cash
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if withdrawal_quote(db, owner_type, owner_id, mid)["ok"] else (lo, mid)
    return math.floor(lo * 100) / 100


def settle_gift(db: Session, owner_type: str, owner_id: int) -> None:
    """After money comes back (a cancelled or refunded order, a withdrawal turned down): a gift a withdrawal already
    ended stays ended, and cash taken back for gift that is no longer used is returned."""
    from .models import WalletEntry, WithdrawRequest
    db.flush()
    b = gift_book(db, owner_type, owner_id)
    extra_gift = round(b["gift"] - b["keep_gift"], 2)
    if extra_gift > 0.005:
        waiting = db.scalar(select(WithdrawRequest).where(WithdrawRequest.owner_type == owner_type,
                                                          WithdrawRequest.owner_id == owner_id, WithdrawRequest.status == "pending"))
        if waiting:  # if that withdrawal is turned down, this gift comes back with the rest
            waiting.gift_forfeited = round(waiting.gift_forfeited + extra_gift, 2)
        db.add(WalletEntry(owner_type=owner_type, owner_id=owner_id, amount=-extra_gift, kind="forfeit", bucket="gift",
                           ref_id=waiting.id if waiting else None, note="هدية مبلغ مسحوب"))
    over = round(b["taken"] - b["owed"], 2)
    if over > 0.005:
        db.add(WalletEntry(owner_type=owner_type, owner_id=owner_id, amount=over, kind="clawback", note="إرجاع خصم الهدية"))


def wallet_charge(db: Session, order: Order, amount: float, note: str) -> None:
    """Take an order's cost from the wallet. Prepaid can't go below zero; a monthly company account can,
    down to its credit limit, and settles at month end."""
    from fastapi import HTTPException
    from .models import Company, WalletEntry
    if amount <= 0:
        return
    otype, oid = order_wallet(order)
    lock_wallet(db, otype, oid)
    floor = 0.0
    if otype == "company":
        c = db.get(Company, oid)
        if c.billing == "monthly":
            floor = -c.credit_limit
    cash, gift = wallet_parts(db, otype, oid)
    if cash + gift - amount < floor - 1e-9:
        raise HTTPException(402, "الرصيد ما يكفي. اشحن المحفظة أو اختر طريقة دفع ثانية")
    # cash first, the gift last; a monthly account's credit only after both
    from_cash = min(amount, max(cash, 0))
    from_gift = min(amount - from_cash, max(gift, 0))
    from_cash = amount - from_gift
    for bucket, part in (("cash", from_cash), ("gift", from_gift)):
        if part > 0:
            db.add(WalletEntry(owner_type=otype, owner_id=oid, amount=-round(part, 2), kind="spend", bucket=bucket,
                               order_id=order.id, note=note))


def wallet_refund(db: Session, order: Order) -> None:
    from .models import WalletEntry
    spent = db.scalars(select(WalletEntry).where(WalletEntry.order_id == order.id)).all()
    if not spent:
        return
    otype, oid = order_wallet(order)
    lock_wallet(db, otype, oid)
    for bucket in ("cash", "gift"):  # each part goes back where it came from: gift to gift, never to cash
        net = -sum(e.amount for e in spent if e.bucket == bucket)
        if net > 0:
            db.add(WalletEntry(owner_type=otype, owner_id=oid, amount=round(net, 2), kind="refund", bucket=bucket,
                               order_id=order.id, note="إرجاع طلب ملغي"))
    settle_gift(db, otype, oid)


def undo_order(db: Session, o: Order) -> None:
    """Everything a cancelled order gives back, whoever cancelled it: money, points and stock."""
    from .models import Product, Redemption
    if o.payment_method in ("wallet", "company"):
        wallet_refund(db, o)
    elif o.payment_status == "paid":
        o.payment_status = "refund_pending"
    red = db.scalar(select(Redemption).where(Redemption.order_id == o.id))
    if red:
        db.add(PointsEntry(user_id=o.user_id, points=red.points, kind="refund", reason="إرجاع نقاط طلب ملغي", order_id=o.id))
    if o.product_id:
        pr = db.get(Product, o.product_id, populate_existing=True, with_for_update=LOCK)
        if pr:
            pr.stock += o.quantity


def company_spend(db: Session, company_id: int, since) -> float:
    return round(float(db.scalar(select(func.coalesce(func.sum(Order.total), 0)).where(
        Order.company_id == company_id, Order.status.not_in(("cancelled", "refunded")), Order.approval != "rejected",
        Order.created_at >= since)) or 0), 2)


def topup_bonus_rate(db: Session, owner_type: str, method: str, amount: float) -> float:
    """3% by bank transfer or SADAD from the minimum (500) up; otherwise 2% for companies and 1% for people."""
    r = rates(db)
    if method in ("transfer", "sadad") and amount >= r["topup_bonus_min"]:
        return r["wallet_bonus_transfer"]
    return r["wallet_bonus_company"] if owner_type == "company" else r["wallet_bonus"]


# ---------- objections after delivery, and what each partner is owed ----------
def partner_base(o: Order) -> float:
    """What the partner sold: the order without the tow, which goes to the tow driver and Terbas, not the workshop."""
    return round(o.total - (o.tow_fee or 0), 2)


def objection_window_open(o: Order) -> bool:
    return o.status == "delivered" and bool(o.objection_until) and utcnow() < o.objection_until


def refund_order(db: Session, o: Order) -> None:
    """Terbas upheld the customer's objection: the whole order is undone. The partner gets nothing for it, Terbas keeps
    no commission, nothing goes to the loyalty fund. Money goes back the way it came: wallet cash to cash and gift to gift;
    cash the customer handed the partner comes back to the customer's wallet as cash (they can withdraw it) and the
    partner owes it to Terbas; card payments go back through the payment company. Points earned are taken back,
    points spent come back, and an unused part goes back on the shop's shelf."""
    from .models import WalletEntry
    was_paid = o.payment_status == "paid"
    o.status = "refunded"
    if o.payment_method in ("wallet", "company"):
        wallet_refund(db, o)
        o.payment_status = "refunded"
    elif o.payment_method == "cash" and was_paid and o.total > 0:
        db.add(WalletEntry(owner_type="user", owner_id=o.user_id, amount=round(o.total, 2), kind="refund", bucket="cash",
                           order_id=o.id, note="استرجاع بعد الاعتراض"))
        o.payment_status = "refunded"
    elif was_paid:
        o.payment_status = "refund_pending"
    take_points_back(db, o)
    from .models import Product, Redemption
    red = db.scalar(select(Redemption).where(Redemption.order_id == o.id))
    if red:
        db.add(PointsEntry(user_id=o.user_id, points=red.points, kind="refund", reason="إرجاع نقاط طلب مسترجع", order_id=o.id))
    if o.product_id:
        pr = db.get(Product, o.product_id, populate_existing=True, with_for_update=LOCK)
        if pr:
            pr.stock += o.quantity


def partner_statement(db: Session, partner_id: int) -> dict:
    """Who owes whom, order by order. Cash jobs: the partner has the money and owes Terbas its commission and the loyalty
    share. Wallet, company and card jobs: Terbas has the money and owes the partner the rest. Points jobs: Terbas pays
    the partner its share of the labor from the loyalty fund. Money is held while the customer can still object."""
    from .models import Objection, PartnerPenalty, PartnerSettlement, Redemption
    now = utcnow()
    penalties = db.scalars(select(PartnerPenalty).where(PartnerPenalty.partner_id == partner_id)
                           .order_by(PartnerPenalty.id.desc())).all()
    open_obj = set(db.scalars(select(Objection.order_id).where(Objection.partner_id == partner_id, Objection.status == "open")))
    lines, due_to_partner, due_from_partner, held = [], 0.0, 0.0, 0.0
    for o in db.scalars(select(Order).where(Order.partner_id == partner_id, Order.status.in_(("delivered", "refunded")))
                        .order_by(Order.delivered_at.desc())):
        if o.status == "delivered" and o.payment_status != "paid":
            continue  # cash not taken yet
        red = db.scalar(select(Redemption).where(Redemption.order_id == o.id))
        base = partner_base(o)
        commission = round(base * o.commission_rate, 2)
        loyalty = round(base * o.loyalty_rate, 2)
        payout = red.platform_payout if red else 0.0
        partner_holds_cash = o.payment_method == "cash"
        if o.status == "refunded":
            to_p, from_p = 0.0, (round(o.total, 2) if partner_holds_cash and o.payment_status == "refunded" else 0.0)
        elif partner_holds_cash:  # they also hold the tow money, which is Terbas's and the driver's
            to_p, from_p = payout, round(commission + loyalty + o.tow_fee, 2)
        else:
            to_p, from_p = round(base - commission - loyalty + payout, 2), 0.0
        # after a proven fraud nothing is held back for them any more: it all settles against what they owe
        is_held = not penalties and o.status == "delivered" and (o.id in open_obj or (o.objection_until and now < o.objection_until))
        net = round(to_p - from_p, 2)
        if is_held:
            held = round(held + net, 2)
        else:
            due_to_partner = round(due_to_partner + to_p, 2)
            due_from_partner = round(due_from_partner + from_p, 2)
        lines.append({"order_id": o.id, "title": o.title, "total": o.total, "tow_fee": o.tow_fee, "status": o.status,
                      "paid_to": "partner" if partner_holds_cash else "terbas", "commission": commission, "loyalty": loyalty,
                      "points_payout": payout, "net": net, "held": bool(is_held),
                      "objection_open": o.id in open_obj,
                      "release_at": o.objection_until.isoformat() if is_held and o.objection_until else None,
                      "delivered_at": o.delivered_at and o.delivered_at.isoformat()})
    settled = db.scalars(select(PartnerSettlement).where(PartnerSettlement.partner_id == partner_id)
                         .order_by(PartnerSettlement.id.desc())).all()
    paid_to = round(sum(s.amount for s in settled if s.amount > 0), 2)
    received = round(-sum(s.amount for s in settled if s.amount < 0), 2)
    penalty_total = round(sum(x.amount for x in penalties), 2)
    balance = round(due_to_partner - due_from_partner - penalty_total - paid_to + received, 2)
    return {"due_to_partner": due_to_partner, "due_from_partner": due_from_partner, "held": held,
            "penalties": penalty_total,
            "penalty_cases": [{"amount": x.amount, "reason": x.reason, "order_id": x.order_id,
                               "at": x.created_at.isoformat()} for x in penalties],
            "paid_to_partner": paid_to, "received_from_partner": received,
            "balance": balance,  # + Terbas owes the partner, - the partner owes Terbas
            "lines": lines[:200],
            "settlements": [{"amount": s.amount, "note": s.note, "at": s.created_at.isoformat()} for s in settled[:50]]}
