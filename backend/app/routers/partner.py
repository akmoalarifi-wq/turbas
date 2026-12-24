"""Partner dashboard: own prices, own products, own numbers. A partner can only touch its own rows."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Offer, Order, Partner, Product, Redemption, ServiceDef
from ..security import Principal, require_partner
from ..services import partner_ratings
from ..storage import MAX_BYTES, get_storage, sniff

router = APIRouter(prefix="/partner", tags=["partner"])


class OfferIn(BaseModel):
    service_def_id: int
    price: float = Field(ge=0, le=100_000)
    duration_days: float = Field(default=1, gt=0, le=90)
    warranty_days: int = Field(default=30, ge=0, le=1825)
    includes: str = Field(default="", max_length=300)
    excludes: str = Field(default="", max_length=300)
    fits_brand_id: int | None = None
    fits_cylinders: int | None = Field(default=None, ge=0, le=16)
    fits_fuel: Literal["petrol", "diesel", "hybrid", "electric"] | None = None
    active: bool = True


class ProductIn(BaseModel):
    kind: Literal["parts", "tires", "batteries", "oils"]
    name: str = Field(max_length=120)
    brand: str = Field(default="", max_length=60)
    grade: str = Field(default="", max_length=30)
    part_number: str = Field(default="", max_length=60)
    price: float = Field(ge=0, le=100_000)
    warranty_days: int = Field(default=0, ge=0, le=1825)
    tire_width: int | None = Field(default=None, ge=100, le=400)
    tire_aspect: int | None = Field(default=None, ge=20, le=95)
    tire_rim: int | None = Field(default=None, ge=10, le=26)
    battery_ah: int | None = Field(default=None, ge=20, le=250)
    viscosity: str | None = Field(default=None, max_length=16)
    volume_l: float | None = Field(default=None, gt=0, le=220)
    fits_brand_id: int | None = None
    fits_model_id: int | None = None
    fits_generation_id: int | None = None
    stock: int = Field(default=0, ge=0, le=100_000)
    active: bool = True


def _me(db: Session, p: Principal) -> Partner:
    return db.get(Partner, p.id)


@router.get("/me")
def me(p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    pt = _me(db, p)
    r = partner_ratings(db, [pt.id])[pt.id]
    return {"id": pt.id, "code": pt.code, "name": pt.legal_name, "kind": pt.kind, "area_id": pt.area_id,
            "google_rating": pt.google_rating, **r}


@router.get("/offers")
def my_offers(p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    rows = db.execute(select(Offer, ServiceDef).join(ServiceDef, ServiceDef.id == Offer.service_def_id)
                      .where(Offer.partner_id == p.id)).all()
    return [{"id": o.id, "service_def_id": s.id, "service_name": s.name, "price": o.price,
             "duration_days": o.duration_days, "warranty_days": o.warranty_days, "includes": o.includes,
             "excludes": o.excludes, "active": o.active} for o, s in rows]


@router.post("/offers", status_code=201)
def add_offer(body: OfferIn, p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    if _me(db, p).kind != "workshop":
        raise HTTPException(403, "الخدمات للورش فقط")
    if not db.get(ServiceDef, body.service_def_id):
        raise HTTPException(422, "الخدمة غير موجودة")
    o = Offer(partner_id=p.id, **body.model_dump())
    db.add(o)
    db.commit()
    return {"id": o.id}


def _own_offer(db: Session, p: Principal, offer_id: int) -> Offer:
    o = db.get(Offer, offer_id)
    if not o or o.partner_id != p.id:
        raise HTTPException(404, "غير موجود")
    return o


@router.put("/offers/{offer_id}")
def edit_offer(offer_id: int, body: OfferIn, p: Principal = Depends(require_partner),
               db: Session = Depends(get_db)):
    o = _own_offer(db, p, offer_id)
    if not db.get(ServiceDef, body.service_def_id):
        raise HTTPException(422, "الخدمة غير موجودة")
    for k, v in body.model_dump().items():
        setattr(o, k, v)
    db.commit()
    return {"ok": True}


@router.delete("/offers/{offer_id}")
def remove_offer(offer_id: int, p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    _own_offer(db, p, offer_id).active = False  # soft delete: old orders keep pointing at it
    db.commit()
    return {"ok": True}


@router.get("/products")
def my_products(p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    st = get_storage()
    return [{"id": x.id, "kind": x.kind, "name": x.name, "brand": x.brand, "price": x.price, "stock": x.stock,
             "active": x.active, "image_url": st.url(x.image_key) if x.image_key else None}
            for x in db.scalars(select(Product).where(Product.partner_id == p.id))]


@router.post("/products", status_code=201)
def add_product(body: ProductIn, p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    if _me(db, p).kind == "workshop":
        raise HTTPException(403, "المنتجات للمحلات فقط")
    x = Product(partner_id=p.id, **body.model_dump())
    db.add(x)
    db.commit()
    return {"id": x.id}


def _own_product(db: Session, p: Principal, product_id: int) -> Product:
    x = db.get(Product, product_id)
    if not x or x.partner_id != p.id:
        raise HTTPException(404, "غير موجود")
    return x


@router.put("/products/{product_id}")
def edit_product(product_id: int, body: ProductIn, p: Principal = Depends(require_partner),
                 db: Session = Depends(get_db)):
    x = _own_product(db, p, product_id)
    for k, v in body.model_dump().items():
        setattr(x, k, v)
    db.commit()
    return {"ok": True}


@router.delete("/products/{product_id}")
def remove_product(product_id: int, p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    _own_product(db, p, product_id).active = False
    db.commit()
    return {"ok": True}


@router.get("/stats")
def stats(p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    orders = db.scalars(select(Order).where(Order.partner_id == p.id)).all()
    done = [o for o in orders if o.status == "delivered" and o.payment_status == "paid"]
    sales = sum(o.total for o in done)
    commission = sum(o.total * o.commission_rate for o in done)
    payouts = sum(r.platform_payout for r in db.scalars(
        select(Redemption).join(Order, Order.id == Redemption.order_id).where(
            Order.partner_id == p.id, Order.status == "delivered")))
    count = lambda st: sum(1 for o in orders if o.status == st)  # noqa: E731
    return {"new": count("pending_confirm"), "confirmed": count("confirmed"), "in_progress": count("in_progress"),
            "delivered": count("delivered"), "cancelled": count("cancelled"),
            "sales": round(sales, 2), "commission": round(commission, 2),
            "points_payouts_from_terbas": round(payouts, 2),
            "net": round(sales - commission + payouts, 2)}


@router.post("/products/{product_id}/image")
async def upload_image(product_id: int, file: UploadFile, p: Principal = Depends(require_partner),
                       db: Session = Depends(get_db)):
    x = _own_product(db, p, product_id)
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "الصورة أكبر من 2 ميجا")
    ext = sniff(data)
    if not ext:
        raise HTTPException(415, "الصورة لازم تكون JPG أو PNG أو WEBP")
    st = get_storage()
    x.image_key = st.put(data, ext)
    db.commit()
    return {"image_url": st.url(x.image_key)}
