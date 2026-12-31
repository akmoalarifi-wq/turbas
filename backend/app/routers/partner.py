"""Partner dashboard: own prices, own products, own numbers. A partner can only touch its own rows."""
from typing import Literal

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    Category, GenuineInvoice, Offer, Order, Partner, Product, Redemption, ServiceDef, VehicleBrand, VehicleModel, utcnow,
)
from ..security import Principal, normalize_phone, require_partner
from ..services import GRADES, genuine_left, is_genuine, mask_contacts, partner_base, partner_ratings, partner_statement, rates
from ..storage import MAX_BYTES, get_storage, prepare_image

router = APIRouter(prefix="/partner", tags=["partner"])


class OfferIn(BaseModel):
    service_def_id: int
    price: float = Field(ge=0, le=100_000)
    duration_days: float = Field(default=1, gt=0, le=90)
    warranty_days: int = Field(default=30, ge=0, le=1825)
    includes: str = Field(default="", max_length=300)
    excludes: str = Field(default="", max_length=300)
    fits_brand_id: int | None = None
    fits_model_id: int | None = None
    fits_group: Literal["asian", "american", "european", "chinese"] | None = None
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
    battery_group: str = Field(default="", max_length=20, pattern=r"^[A-Za-z0-9 \-]*$")  # size code: DIN75, H6, 24F
    viscosity: str | None = Field(default=None, max_length=16)
    volume_l: float | None = Field(default=None, gt=0, le=220)
    fits_brand_id: int | None = None
    fits_model_id: int | None = None
    fits_generation_id: int | None = None
    stock: int = Field(default=0, ge=0, le=100_000)
    active: bool = True


def _clean(data: dict) -> dict:
    """What customers read can't carry a phone number or a link. Part numbers stay unless they're really a mobile."""
    for k, limit in (("includes", None), ("excludes", None), ("name", 120), ("brand", 60), ("grade", 30)):
        if data.get(k):
            data[k] = mask_contacts(data[k], limit)
    if data.get("part_number"):
        try:
            normalize_phone(data["part_number"])
            data["part_number"] = ""
        except ValueError:
            pass
    if "grade" in data:
        data["grade"] = "أصلي" if is_genuine(data["grade"]) else (data["grade"] or "").strip()
        if data["grade"] not in GRADES:
            raise HTTPException(422, "اختر الدرجة: أصلي أو درجة أولى أو تجاري")
    return data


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
    return [{"id": o.id, "service_def_id": s.id, "service_name": s.name, "price": o.price, "fits_group": o.fits_group,
             "fits_brand_id": o.fits_brand_id, "fits_model_id": o.fits_model_id,
             "duration_days": o.duration_days, "warranty_days": o.warranty_days, "includes": o.includes,
             "excludes": o.excludes, "active": o.active} for o, s in rows]


@router.post("/offers", status_code=201)
def add_offer(body: OfferIn, p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    if _me(db, p).kind != "workshop":
        raise HTTPException(403, "الخدمات للورش فقط")
    if not db.get(ServiceDef, body.service_def_id):
        raise HTTPException(422, "الخدمة غير موجودة")
    o = Offer(partner_id=p.id, **_clean(body.model_dump()))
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
    # only what was sent: a screen that doesn't show "fits which car" must not wipe it
    for k, v in _clean(body.model_dump(exclude_unset=True)).items():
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
    x = Product(partner_id=p.id, **_clean(body.model_dump()))
    db.add(x)
    db.commit()
    return {"id": x.id}


def _own_product(db: Session, p: Principal, product_id: int) -> Product:
    x = db.get(Product, product_id)
    if not x or x.partner_id != p.id:
        raise HTTPException(404, "غير موجود")
    return x


@router.get("/products/{product_id}")
def get_product(product_id: int, p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    x = _own_product(db, p, product_id)
    out = {c.name: getattr(x, c.name) for c in Product.__table__.columns if c.name not in ("partner_id", "image_key")}
    out["image_url"] = get_storage().url(x.image_key) if x.image_key else None
    return out


@router.put("/products/{product_id}")
def edit_product(product_id: int, body: ProductIn, p: Principal = Depends(require_partner),
                 db: Session = Depends(get_db)):
    x = _own_product(db, p, product_id)
    # only what was sent: a screen that doesn't show "fits which car" must not wipe it
    data = _clean(body.model_dump(exclude_unset=True))
    # a dealer invoice was approved for this part: renaming it would sell something else as genuine on the same invoice
    if any(k in data and (data[k] or "") != (getattr(x, k) or "") for k in ("kind", "name", "brand", "part_number")) and \
            db.scalar(select(GenuineInvoice.id).where(GenuineInvoice.product_id == x.id,
                                                      GenuineInvoice.status.in_(("pending", "approved"))).limit(1)):
        raise HTTPException(409, "هالقطعة مربوطة بفاتورة وكيل، فما يتغير اسمها ولا رقمها. لو هي قطعة ثانية أضفها كمنتج جديد")
    for k, v in data.items():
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
    sales = sum(partner_base(o) for o in done)  # the tow isn't the workshop's sale
    commission = sum(partner_base(o) * o.commission_rate for o in done)
    loyalty = sum(partner_base(o) * o.loyalty_rate for o in done)
    payouts = sum(r.platform_payout for r in db.scalars(
        select(Redemption).join(Order, Order.id == Redemption.order_id).where(
            Order.partner_id == p.id, Order.status == "delivered")))
    st = partner_statement(db, p.id)
    count = lambda st: sum(1 for o in orders if o.status == st)  # noqa: E731
    return {"new": count("pending_confirm"), "confirmed": count("confirmed"), "in_progress": count("in_progress"),
            "delivered": count("delivered"), "cancelled": count("cancelled"),
            "sales": round(sales, 2), "commission": round(commission, 2), "loyalty": round(loyalty, 2),
            "points_payouts_from_terbas": round(payouts, 2),
            "net": round(sales - commission - loyalty + payouts, 2),
            "held": st["held"], "balance": st["balance"], "refunded": count("refunded")}


@router.get("/payouts")
def my_payouts(p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    """مستحقاتي: what Terbas owes this partner, what it owes Terbas, and what's held while customers can still object."""
    return partner_statement(db, p.id)


@router.post("/products/{product_id}/image")
async def upload_image(product_id: int, file: UploadFile, p: Principal = Depends(require_partner),
                       db: Session = Depends(get_db)):
    x = _own_product(db, p, product_id)
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "الصورة أكبر من 2 ميجا")
    data, ext = prepare_image(data)
    if not ext:
        raise HTTPException(415, "الصورة لازم تكون JPG أو PNG أو WEBP")
    st = get_storage()
    x.image_key = st.put(data, ext)
    db.commit()
    return {"image_url": st.url(x.image_key)}


# ---------- genuine parts: terms, dealer invoices, what's left to sell as genuine ----------
GENUINE_TERMS = [
    "ما أبيع قطعة على إنها أصلية إلا إذا عندي فاتورة شرائها من الوكيل أو موزع معتمد، وأرفعها لترباس.",
    "اللي يزيد عن كمية الفاتورة ينعرض تجاري بعمولة التجاري.",
    "ترباس تقدر تشتري من محلي كعميل عادي وتفحص القطعة عند الوكيل.",
    "لو ثبت إني بعت قطعة تجارية أو مقلدة على إنها أصلية: أرجّع للعميل فلوسه كاملة، وتوقف ترباس حسابي، "
    "وأدفع غرامة {penalty} ريال عن كل حالة، تنخصم من مستحقاتي عند ترباس والباقي دين علي.",
]


def _terms(db: Session) -> list[str]:
    pen = f"{rates(db)['fraud_penalty']:,.0f}"
    return [t.replace("{penalty}", pen) for t in GENUINE_TERMS]


@router.get("/genuine")
def genuine(p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    pt = db.get(Partner, p.id)
    parts = db.scalars(select(Product).where(Product.partner_id == p.id, Product.kind == "parts")).all()
    invs = db.scalars(select(GenuineInvoice).where(GenuineInvoice.partner_id == p.id).order_by(GenuineInvoice.id.desc())).all()
    st = get_storage()
    return {"terms": _terms(db), "accepted_at": pt.genuine_terms_at and pt.genuine_terms_at.isoformat(),
            "products": [{"id": x.id, "name": x.name, "part_number": x.part_number, "listed_genuine": is_genuine(x.grade),
                          "genuine_left": genuine_left(db, x)} for x in parts],
            "invoices": [{"id": i.id, "product_id": i.product_id, "supplier_name": i.supplier_name, "quantity": i.quantity,
                          "status": i.status, "note": i.note, "image_url": st.url(i.image_key),
                          "at": i.created_at.isoformat()} for i in invs[:100]]}


@router.post("/genuine/terms")
def accept_genuine_terms(p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    """The shop agrees, in the app, before anything it lists sells as genuine."""
    pt = db.get(Partner, p.id)
    if pt.kind == "workshop":
        raise HTTPException(403, "هذي للمحلات")
    if not pt.genuine_terms_at:
        pt.genuine_terms_at = utcnow()
        db.commit()
    return {"accepted_at": pt.genuine_terms_at.isoformat()}


@router.post("/genuine/invoices", status_code=201)
async def upload_genuine_invoice(file: UploadFile, product_id: int = Form(...), quantity: int = Form(..., ge=1, le=10_000),
                                 supplier_name: str = Form(..., min_length=2, max_length=120),
                                 supplier_vat: str = Form("", pattern=r"^(3\d{13}3)?$"),
                                 p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    """A photo of the dealer's invoice. The admin checks its QR (seller name and VAT number) against the dealer."""
    pt = db.get(Partner, p.id)
    if not pt.genuine_terms_at:
        raise HTTPException(409, "وافق على شروط القطع الأصلية أول")
    x = _own_product(db, p, product_id)
    if x.kind != "parts":
        raise HTTPException(422, "فاتورة الوكيل للقطع")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "الصورة أكبر من 2 ميجا")
    data, ext = prepare_image(data)
    if not ext:
        raise HTTPException(415, "الصورة لازم تكون JPG أو PNG أو WEBP")
    inv = GenuineInvoice(partner_id=p.id, product_id=x.id, quantity=quantity, supplier_name=mask_contacts(supplier_name.strip(), 120),
                         supplier_vat=supplier_vat, image_key=get_storage().put(data, ext))
    db.add(inv)
    db.commit()
    return {"id": inv.id, "status": inv.status}


# ---------- fast data entry ----------
# A "scope" says which cars a price is for: all cars (no scope), a car group, one make, or one model.
# The customer always sees the most specific price that fits their car.
Group = Literal["asian", "american", "european", "chinese"]


class BulkPriceRow(BaseModel):
    service_def_id: int
    price: float | None = Field(default=None, ge=0, le=100_000)  # None = no price for this scope


class BulkPricesIn(BaseModel):
    rows: list[BulkPriceRow] = Field(max_length=150)
    duration_days: float = Field(default=1, gt=0, le=90)
    warranty_days: int = Field(default=30, ge=0, le=1825)
    group: Group | None = None
    brand_id: int | None = None
    model_id: int | None = None


def _scope(db: Session, group: str | None, brand_id: int | None, model_id: int | None) -> dict:
    if sum(x is not None for x in (group, brand_id, model_id)) > 1:
        raise HTTPException(422, "اختر نوع واحد: مجموعة أو ماركة أو موديل")
    if brand_id is not None and not db.get(VehicleBrand, brand_id):
        raise HTTPException(422, "الماركة غير موجودة")
    if model_id is not None and not db.get(VehicleModel, model_id):
        raise HTTPException(422, "الموديل غير موجود")
    return {"fits_group": group, "fits_brand_id": brand_id, "fits_model_id": model_id}


def _in_scope(q, sc: dict):
    for col in ("fits_group", "fits_brand_id", "fits_model_id"):
        v = sc[col]
        q = q.where(getattr(Offer, col).is_(None) if v is None else getattr(Offer, col) == v)
    return q.where(Offer.fits_cylinders.is_(None), Offer.fits_fuel.is_(None))


@router.get("/price-board")
def price_board(category_id: int, group: Group | None = None, brand_id: int | None = None, model_id: int | None = None,
                p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    """Every service in a category with my price for this scope, plus my all-cars price to compare."""
    if _me(db, p).kind != "workshop":
        raise HTTPException(403, "الخدمات للورش فقط")
    sc = _scope(db, group, brand_id, model_id)
    cats = select(Category.id).where(or_(Category.id == category_id, Category.parent_id == category_id))
    svcs = db.scalars(select(ServiceDef).where(ServiceDef.category_id.in_(cats)).order_by(ServiceDef.id)).all()
    base = select(Offer).where(Offer.partner_id == p.id, Offer.active.is_(True))
    mine = {o.service_def_id: o for o in db.scalars(_in_scope(base, sc))}
    general = {o.service_def_id: o for o in db.scalars(_in_scope(base, _scope(db, None, None, None)))}
    return [{"service_def_id": sd.id, "name": sd.name,
             "price": mine[sd.id].price if sd.id in mine else None,
             "duration_days": mine[sd.id].duration_days if sd.id in mine else None,
             "warranty_days": mine[sd.id].warranty_days if sd.id in mine else None,
             "general_price": general[sd.id].price if sd.id in general else None} for sd in svcs]


@router.post("/offers/bulk")
def bulk_prices(body: BulkPricesIn, p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    """Save many prices at once for one scope. A row with no price removes this scope's price
    (for all cars: stops the service; for a group/make/model: the all-cars price applies again)."""
    if _me(db, p).kind != "workshop":
        raise HTTPException(403, "الخدمات للورش فقط")
    sc = _scope(db, body.group, body.brand_id, body.model_id)
    ids = {r.service_def_id for r in body.rows}
    if len(ids) != len(body.rows):
        raise HTTPException(422, "خدمة مكررة")
    known = set(db.scalars(select(ServiceDef.id).where(ServiceDef.id.in_(ids))))
    if known != ids:
        raise HTTPException(422, "خدمة غير موجودة")
    existing = {o.service_def_id: o for o in db.scalars(_in_scope(
        select(Offer).where(Offer.partner_id == p.id, Offer.service_def_id.in_(ids)), sc))}
    saved = stopped = 0
    for r in body.rows:
        o = existing.get(r.service_def_id)
        if r.price is None:
            if o and o.active:
                o.active = False
                stopped += 1
            continue
        if o is None:
            o = Offer(partner_id=p.id, service_def_id=r.service_def_id, **sc)
            db.add(o)
        o.price, o.duration_days, o.warranty_days, o.active = r.price, body.duration_days, body.warranty_days, True
        saved += 1
    db.commit()
    return {"saved": saved, "stopped": stopped}


class ProductPatch(BaseModel):
    id: int
    price: float | None = Field(default=None, ge=0, le=100_000)
    stock: int | None = Field(default=None, ge=0, le=100_000)
    active: bool | None = None


class BulkProductsIn(BaseModel):
    rows: list[ProductPatch] = Field(max_length=300)


@router.patch("/products/bulk")
def bulk_products(body: BulkProductsIn, p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    """Update price/stock/active of many own products at once."""
    ids = [r.id for r in body.rows]
    mine = {x.id: x for x in db.scalars(select(Product).where(Product.id.in_(ids), Product.partner_id == p.id))}
    if len(mine) != len(set(ids)):
        raise HTTPException(404, "منتج غير موجود")
    for r in body.rows:
        x = mine[r.id]
        for k in ("price", "stock", "active"):
            v = getattr(r, k)
            if v is not None:
                setattr(x, k, v)
    db.commit()
    return {"updated": len(body.rows)}


@router.post("/products/{product_id}/duplicate", status_code=201)
def duplicate_product(product_id: int, p: Principal = Depends(require_partner), db: Session = Depends(get_db)):
    """Copy a product (e.g. same tire in another size) to edit instead of typing it again. Photo isn't copied."""
    x = _own_product(db, p, product_id)
    cols = {c.name: getattr(x, c.name) for c in Product.__table__.columns if c.name not in ("id", "image_key")}
    cols["stock"] = 0
    y = Product(**cols)
    db.add(y)
    db.commit()
    return {"id": y.id}
