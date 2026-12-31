"""Database tables for Terbas v2."""
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------- partner kinds / main sections ----------
PARTNER_KINDS = ("workshop", "parts", "tires", "batteries", "oils")
PRODUCT_KINDS = ("parts", "tires", "batteries", "oils")
DELIVERY_OPTIONS = ("pickup", "to_workshop", "to_customer")
PAYMENT_METHODS = ("cash", "mada", "apple_pay", "stc_pay", "tamara", "tabby", "wallet", "company")


class Area(Base):
    """Industrial area (صناعية) a customer picks first."""
    __tablename__ = "areas"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


# ---------- people ----------
class Company(Base):
    """A fleet customer: its cars, people, budget and how it pays."""
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    cr_number: Mapped[str] = mapped_column(String(20), default="")
    vat_number: Mapped[str] = mapped_column(String(15), default="")
    billing: Mapped[str] = mapped_column(String(10), default="prepaid")  # prepaid (wallet) | monthly (pays end of month)
    credit_limit: Mapped[float] = mapped_column(Float, default=0)  # monthly billing: how far the account may go below zero
    approval_limit: Mapped[float] = mapped_column(Float, default=500)  # orders above this wait for the manager
    monthly_budget: Mapped[float] = mapped_column(Float, default=0)  # 0 = none
    annual_budget: Mapped[float] = mapped_column(Float, default=0)
    auto_assign: Mapped[bool] = mapped_column(Boolean, default=False)  # pick the best-rated workshop for them
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str | None] = mapped_column(String(16), unique=True, index=True)  # +9665XXXXXXXX, NULL after deletion
    name: Mapped[str] = mapped_column(String(80), default="")
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    suspended_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # repeated no-shows
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"), nullable=True, index=True)
    company_role: Mapped[str] = mapped_column(String(10), default="")  # manager | member
    # a company asked them to join; nothing changes until they accept
    company_invite_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"), nullable=True)
    company_invite_role: Mapped[str] = mapped_column(String(10), default="", server_default="")

    cars: Mapped[list["Car"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Partner(Base):
    """Workshop or shop. legal_name and phone are NEVER sent to customers."""
    __tablename__ = "partners"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(16), unique=True)  # e.g. WR-1001, shown to customers
    legal_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.id"))
    map_url: Mapped[str] = mapped_column(String(300), default="")  # shown only after the partner confirms an order
    google_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    vat_number: Mapped[str] = mapped_column(String(15), default="")  # 15 digits when VAT-registered; printed on invoices
    cr_number: Mapped[str] = mapped_column(String(20), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # agreed in the app to the genuine-parts terms (invoice proof, refund and a penalty if caught faking)
    genuine_terms_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    __table_args__ = (CheckConstraint(f"kind IN {PARTNER_KINDS}", name="partner_kind"),)


# ---------- vehicles ----------
class VehicleBrand(Base):
    __tablename__ = "vehicle_brands"
    id: Mapped[int] = mapped_column(primary_key=True)
    name_ar: Mapped[str] = mapped_column(String(60), unique=True)
    name_en: Mapped[str] = mapped_column(String(60))
    sort: Mapped[int] = mapped_column(Integer, default=0)
    group: Mapped[str] = mapped_column(String(16), default="")  # asian | american | european | chinese


class VehicleModel(Base):
    __tablename__ = "vehicle_models"
    id: Mapped[int] = mapped_column(primary_key=True)
    brand_id: Mapped[int] = mapped_column(ForeignKey("vehicle_brands.id"), index=True)
    name_ar: Mapped[str] = mapped_column(String(60))
    name_en: Mapped[str] = mapped_column(String(60))


class VehicleGeneration(Base):
    __tablename__ = "vehicle_generations"
    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("vehicle_models.id"), index=True)
    year_from: Mapped[int] = mapped_column(Integer)
    year_to: Mapped[int] = mapped_column(Integer)
    # what fits it, each with where it came from; empty means not confirmed, and the app says so instead of guessing
    battery_group: Mapped[str] = mapped_column(String(20), default="", server_default="")  # e.g. DIN75, H6, 24F
    battery_ah: Mapped[int | None] = mapped_column(Integer, nullable=True)
    battery_source: Mapped[str] = mapped_column(String(300), default="", server_default="")
    tire_sizes: Mapped[str] = mapped_column(String(200), default="", server_default="")  # "215/55R17,235/45R18"
    tire_source: Mapped[str] = mapped_column(String(300), default="", server_default="")


class Car(Base):
    __tablename__ = "cars"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    # empty when the customer's car isn't in our list yet: they type it, and the admin adds it to the catalog
    brand_id: Mapped[int | None] = mapped_column(ForeignKey("vehicle_brands.id"), nullable=True)
    model_id: Mapped[int | None] = mapped_column(ForeignKey("vehicle_models.id"), nullable=True)
    custom_make: Mapped[str] = mapped_column(String(40), default="", server_default="")
    custom_model: Mapped[str] = mapped_column(String(40), default="", server_default="")
    # what the customer read off their own battery, used for "المناسب لسيارتي" when we have no confirmed size
    battery_ah: Mapped[int | None] = mapped_column(Integer, nullable=True)
    generation_id: Mapped[int | None] = mapped_column(ForeignKey("vehicle_generations.id"), nullable=True)
    year: Mapped[int] = mapped_column(Integer)
    cylinders: Mapped[int] = mapped_column(Integer)
    fuel: Mapped[str] = mapped_column(String(16))  # petrol | diesel | hybrid | electric
    color: Mapped[str] = mapped_column(String(30), default="")
    plate: Mapped[str] = mapped_column(String(20), default="")  # fleets tell cars apart by plate
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"), nullable=True, index=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)

    user: Mapped[User] = relationship(back_populates="cars")


# ---------- catalog ----------
class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), nullable=True)
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    icon: Mapped[str] = mapped_column(String(8), default="")
    sort: Mapped[int] = mapped_column(Integer, default=0)


class ServiceDef(Base):
    __tablename__ = "service_defs"
    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    includes: Mapped[str] = mapped_column(Text, default="")
    excludes: Mapped[str] = mapped_column(Text, default="")
    # a part comes off and a new one goes on: the workshop must add 4 photos before delivering
    part_replacement: Mapped[bool] = mapped_column(Boolean, default=False)


class Offer(Base):
    """A workshop's price for one service."""
    __tablename__ = "offers"
    id: Mapped[int] = mapped_column(primary_key=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    service_def_id: Mapped[int] = mapped_column(ForeignKey("service_defs.id"), index=True)
    price: Mapped[float] = mapped_column(Float)  # labor price, SAR
    duration_days: Mapped[float] = mapped_column(Float, default=1)
    warranty_days: Mapped[int] = mapped_column(Integer, default=30)
    includes: Mapped[str] = mapped_column(Text, default="")
    excludes: Mapped[str] = mapped_column(Text, default="")
    # optional fit filters (NULL = fits all)
    fits_brand_id: Mapped[int | None] = mapped_column(ForeignKey("vehicle_brands.id"), nullable=True)
    fits_model_id: Mapped[int | None] = mapped_column(ForeignKey("vehicle_models.id"), nullable=True)
    fits_group: Mapped[str | None] = mapped_column(String(16), nullable=True)
    fits_cylinders: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fits_fuel: Mapped[str | None] = mapped_column(String(16), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    __table_args__ = (CheckConstraint("price >= 0", name="offer_price_nonneg"),)


class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    name: Mapped[str] = mapped_column(String(120))
    brand: Mapped[str] = mapped_column(String(60), default="")
    grade: Mapped[str] = mapped_column(String(30), default="")  # أصلي / درجة أولى / تجاري
    part_number: Mapped[str] = mapped_column(String(60), default="")
    price: Mapped[float] = mapped_column(Float)
    warranty_days: Mapped[int] = mapped_column(Integer, default=0)
    # tires
    tire_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tire_aspect: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tire_rim: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # batteries
    battery_ah: Mapped[int | None] = mapped_column(Integer, nullable=True)
    battery_group: Mapped[str] = mapped_column(String(20), default="", server_default="")  # size code, e.g. DIN75
    # oils
    viscosity: Mapped[str | None] = mapped_column(String(16), nullable=True)
    volume_l: Mapped[float | None] = mapped_column(Float, nullable=True)
    # fit (NULL = universal)
    fits_brand_id: Mapped[int | None] = mapped_column(ForeignKey("vehicle_brands.id"), nullable=True)
    fits_model_id: Mapped[int | None] = mapped_column(ForeignKey("vehicle_models.id"), nullable=True)
    fits_generation_id: Mapped[int | None] = mapped_column(ForeignKey("vehicle_generations.id"), nullable=True)
    stock: Mapped[int] = mapped_column(Integer, default=0)
    image_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    __table_args__ = (
        CheckConstraint(f"kind IN {PRODUCT_KINDS}", name="product_kind"),
        CheckConstraint("price >= 0", name="product_price_nonneg"),
    )


class Promotion(Base):
    """Home-screen offers box."""
    __tablename__ = "promotions"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text, default="")
    offer_id: Mapped[int | None] = mapped_column(ForeignKey("offers.id"), nullable=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


# ---------- orders ----------
ORDER_STATUSES = ("pending_confirm", "confirmed", "in_progress", "delivered", "cancelled")


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    car_id: Mapped[int | None] = mapped_column(ForeignKey("cars.id"), nullable=True)
    car_summary: Mapped[str] = mapped_column(String(120), default="")  # kept after a car/account is deleted
    offer_id: Mapped[int | None] = mapped_column(ForeignKey("offers.id"), nullable=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(120))
    labor_price: Mapped[float] = mapped_column(Float, default=0)
    parts_price: Mapped[float] = mapped_column(Float, default=0)
    delivery_option: Mapped[str] = mapped_column(String(16), default="pickup")
    delivery_fee: Mapped[float] = mapped_column(Float, default=0)
    delivery_address: Mapped[str] = mapped_column(String(300), default="")  # shown to the partner after it confirms
    customer_note: Mapped[str] = mapped_column(String(500), default="")  # the customer's own words about the problem
    points_discount: Mapped[float] = mapped_column(Float, default=0)  # labor covered by points
    total: Mapped[float] = mapped_column(Float, default=0)  # what the customer pays
    commission_rate: Mapped[float] = mapped_column(Float, default=0)
    loyalty_rate: Mapped[float] = mapped_column(Float, default=0)  # share paid into the shared loyalty fund
    duration_days: Mapped[float] = mapped_column(Float, default=0)  # the workshop's stated time for the job
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    no_show: Mapped[bool] = mapped_column(Boolean, default=False)  # the workshop says the customer never came
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"), nullable=True, index=True)
    approval: Mapped[str] = mapped_column(String(10), default="")  # "" | pending | approved | rejected (fleet manager)
    tow: Mapped[bool] = mapped_column(Boolean, default=False)  # tow truck takes the car to the workshop and back
    tow_fee: Mapped[float] = mapped_column(Float, default=0)
    tow_driver_share: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")  # of tow_fee, the driver's
    tow_trip: Mapped[str] = mapped_column(String(8), default="", server_default="")  # one_way | round
    tow_truck: Mapped[str] = mapped_column(String(10), default="", server_default="")  # regular | hydraulic
    genuine: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")  # sold as genuine, backed by an invoice
    tow_address: Mapped[str] = mapped_column(String(300), default="")
    warranty_days: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="pending_confirm", index=True)
    payment_method: Mapped[str] = mapped_column(String(16), default="cash")
    payment_status: Mapped[str] = mapped_column(String(16), default="unpaid")  # unpaid | paid | refund_pending | refunded
    refund_note: Mapped[str] = mapped_column(String(160), default="", server_default="")  # how a cash refund was paid back
    payment_reference: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    cancel_reason: Mapped[str] = mapped_column(String(200), default="")
    cancelled_by: Mapped[str] = mapped_column(String(10), default="")
    appointment_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # after delivery the customer can object for a few days; the partner's money is held until then
    objection_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    points_awarded: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    sender_role: Mapped[str] = mapped_column(String(10))  # customer | partner | admin
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Review(Base):
    """Multi-axis review, allowed after the order is delivered and paid."""
    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    dealing: Mapped[int] = mapped_column(Integer)
    quality: Mapped[int] = mapped_column(Integer)
    timeliness: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class WarrantyReview(Base):
    """Asked after the warranty period ends: did the workshop honor it?"""
    __tablename__ = "warranty_reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    needed_warranty: Mapped[bool] = mapped_column(Boolean)
    honored: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# ---------- loyalty ----------
class PointsEntry(Base):
    __tablename__ = "points_ledger"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    points: Mapped[int] = mapped_column(Integer)  # + earn, - spend
    kind: Mapped[str] = mapped_column(String(10), default="earn")  # earn | bonus | spend | refund | expire
    reason: Mapped[str] = mapped_column(String(60))
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Reward(Base):
    """A labor-only service redeemable with points. brand_id NULL = default price for all brands."""
    __tablename__ = "rewards"
    id: Mapped[int] = mapped_column(primary_key=True)
    service_def_id: Mapped[int] = mapped_column(ForeignKey("service_defs.id"))
    brand_id: Mapped[int | None] = mapped_column(ForeignKey("vehicle_brands.id"), nullable=True)
    points_cost: Mapped[int] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    __table_args__ = (UniqueConstraint("service_def_id", "brand_id", name="reward_service_brand"),)


class Redemption(Base):
    __tablename__ = "redemptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reward_id: Mapped[int] = mapped_column(ForeignKey("rewards.id"))
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True)
    points: Mapped[int] = mapped_column(Integer)
    platform_payout: Mapped[float] = mapped_column(Float)  # what Terbas pays the workshop
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# ---------- auth ----------
class OtpChallenge(Base):
    __tablename__ = "otp_challenges"
    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(16), index=True)
    purpose: Mapped[str] = mapped_column(String(10))  # customer | partner | admin
    code_hash: Mapped[str] = mapped_column(String(64))
    ip: Mapped[str] = mapped_column(String(45), default="", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(10))
    subject_id: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PushToken(Base):
    __tablename__ = "push_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(200), unique=True)
    role: Mapped[str] = mapped_column(String(10))
    subject_id: Mapped[int] = mapped_column(Integer, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Report(Base):
    """A user reporting abusive chat/review content (App Store guideline 1.2)."""
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    reporter_role: Mapped[str] = mapped_column(String(10))
    reporter_id: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class OrderAddon(Base):
    """Extra work or parts the partner finds during the job. Only added to the bill if the customer accepts."""
    __tablename__ = "order_addons"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # labor | parts
    title: Mapped[str] = mapped_column(String(120))
    price: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | accepted | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (CheckConstraint("price > 0", name="addon_price_pos"),)


class SupportMessage(Base):
    """Technical support chat between a customer or partner and the Terbas team."""
    __tablename__ = "support_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(10), index=True)  # customer | partner
    subject_id: Mapped[int] = mapped_column(Integer, index=True)
    from_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CancelRequest(Base):
    """After accepting, a workshop can't cancel by itself: it asks, and the Terbas team decides."""
    __tablename__ = "cancel_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | approved | rejected
    decision_note: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Invoice(Base):
    """Issued once an order is delivered and paid. The workshop or shop is the seller.
    Kept frozen (lines as JSON) so it can later be reported to ZATCA as is."""
    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)  # e.g. WR-1001-000017
    uuid: Mapped[str] = mapped_column(String(36), unique=True)
    kind: Mapped[str] = mapped_column(String(16))  # simplified_tax | receipt (seller not VAT-registered)
    seller_name: Mapped[str] = mapped_column(String(120))
    seller_vat: Mapped[str] = mapped_column(String(15), default="")
    seller_cr: Mapped[str] = mapped_column(String(20), default="")
    lines_json: Mapped[str] = mapped_column(Text)
    total_excl_vat: Mapped[float] = mapped_column(Float)
    vat_amount: Mapped[float] = mapped_column(Float)
    total: Mapped[float] = mapped_column(Float)
    qr_tlv: Mapped[str] = mapped_column(Text, default="")  # ZATCA phase-1 QR (base64 TLV)
    issued_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class OrderPhoto(Base):
    """Proof photos for a part replacement: the old part on the car and off it, the new part before and after fitting.
    Required for part-replacement services before the order can be delivered. For warranty and disputes."""
    __tablename__ = "order_photos"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # old_before | old_after | new_before | new_after
    image_key: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RateSetting(Base):
    """Commission and loyalty rates the admin can change without a new release."""
    __tablename__ = "rate_settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class WalletEntry(Base):
    """Prepaid credit for a company or a person, usable only on Terbas (closed loop).
    Top-ups are confirmed by the admin after the money arrives; the bonus comes out of Terbas's commission."""
    __tablename__ = "wallet_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_type: Mapped[str] = mapped_column(String(10), index=True)  # company | user
    owner_id: Mapped[int] = mapped_column(Integer, index=True)
    amount: Mapped[float] = mapped_column(Float)  # + top-up / bonus / refund, - spend
    kind: Mapped[str] = mapped_column(String(10))  # topup | bonus | spend | refund | payment | withdraw | forfeit | clawback
    # cash: what they paid in. gift: the top-up bonus from Terbas, spent last. Both are spent only on orders at Terbas
    # partners: nothing is withdrawn or transferred (withdraw/forfeit/clawback entries are from before Dec 31 2026).
    bucket: Mapped[str] = mapped_column(String(5), default="cash", server_default="cash")
    note: Mapped[str] = mapped_column(String(200), default="")
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), nullable=True)
    # the top-up (topup, bonus) or the withdrawal (withdraw, clawback, forfeit) this entry belongs to
    ref_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Objection(Base):
    """The customer says the job or part wasn't right, within the window after delivery. Terbas decides:
    refund the customer, or release the money to the partner."""
    __tablename__ = "objections"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | refunded | released
    decision_note: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class GenuineInvoice(Base):
    """A shop's purchase invoice from the dealer or an authorised distributor. Once the admin approves it, the shop can
    sell that many of the part as genuine; past that quantity it sells as commercial."""
    __tablename__ = "genuine_invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    supplier_name: Mapped[str] = mapped_column(String(120))
    supplier_vat: Mapped[str] = mapped_column(String(15), default="")
    quantity: Mapped[int] = mapped_column(Integer)
    image_key: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | approved | rejected
    note: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PartnerPenalty(Base):
    """A proven case of selling fake parts as genuine, recorded by the admin with a reason and evidence."""
    __tablename__ = "partner_penalties"
    id: Mapped[int] = mapped_column(primary_key=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), nullable=True)
    amount: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(String(500))
    evidence: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class TowDriver(Base):
    """The tow driver Terbas works with. The admin sends each job to them by WhatsApp from the order page."""
    __tablename__ = "tow_drivers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PartnerSettlement(Base):
    """Money that actually moved between Terbas and a partner: + Terbas paid the partner, - the partner paid Terbas."""
    __tablename__ = "partner_settlements"
    id: Mapped[int] = mapped_column(primary_key=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    amount: Mapped[float] = mapped_column(Float)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class WithdrawRequest(Base):
    """Taking cash out of a wallet. The admin sends it back to the account it came from, then confirms.
    Kept for records only: withdrawals were removed from the wallet on Dec 31 2026."""
    __tablename__ = "withdraw_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_type: Mapped[str] = mapped_column(String(10), index=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True)
    amount: Mapped[float] = mapped_column(Float)
    # held when asked, so the money can't be spent while the admin is sending it back
    clawback: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")  # gift used beyond what spending earned
    gift_forfeited: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | confirmed | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class TopupRequest(Base):
    """A customer or company says it transferred money; the admin confirms when it arrives."""
    __tablename__ = "topup_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_type: Mapped[str] = mapped_column(String(10))
    owner_id: Mapped[int] = mapped_column(Integer, index=True)
    amount: Mapped[float] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String(10), default="transfer")  # transfer | sadad | card
    reference: Mapped[str] = mapped_column(String(40), default="")  # SADAD bill number from the payment provider, later
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | confirmed | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
