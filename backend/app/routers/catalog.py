"""Public browsing: areas, sections, categories, workshop offers, products, vehicles, promotions.
No partner legal name or phone ever leaves these endpoints."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    Area, Car, Category, Offer, Partner, Product, Promotion, ServiceDef, VehicleBrand, VehicleGeneration,
    VehicleModel, utcnow,
)
from ..security import Principal, current_principal
from ..services import area_names, partner_ratings, public_partner
from ..storage import get_storage

router = APIRouter(tags=["catalog"])

SECTIONS = [
    {"id": "workshop", "name": "ورش", "icon": "🔧"},
    {"id": "parts", "name": "قطع غيار", "icon": "🔩"},
    {"id": "tires", "name": "كفرات", "icon": "🛞"},
    {"id": "batteries", "name": "بطاريات", "icon": "🔋"},
    {"id": "oils", "name": "زيوت", "icon": "🛢️"},
]

Sort = Literal["price_asc", "price_desc", "rating_desc", "rating_asc"]


@router.get("/areas")
def areas(db: Session = Depends(get_db)):
    return [{"id": a.id, "name": a.name} for a in db.scalars(select(Area).where(Area.active.is_(True)))]


@router.get("/home")
def home(db: Session = Depends(get_db)):
    now = utcnow()
    promos = db.scalars(select(Promotion).where(
        Promotion.active.is_(True),
        or_(Promotion.starts_at.is_(None), Promotion.starts_at <= now),
        or_(Promotion.ends_at.is_(None), Promotion.ends_at >= now),
    )).all()
    return {
        "sections": SECTIONS,
        "promotions": [{"id": p.id, "title": p.title, "body": p.body, "offer_id": p.offer_id,
                        "product_id": p.product_id} for p in promos],
    }


@router.get("/categories")
def categories(parent_id: int | None = None, db: Session = Depends(get_db)):
    q = select(Category).order_by(Category.sort)
    q = q.where(Category.parent_id.is_(None)) if parent_id is None else q.where(Category.parent_id == parent_id)
    return [{"id": c.id, "slug": c.slug, "name": c.name, "icon": c.icon} for c in db.scalars(q)]


@router.get("/services")
def services(category_id: int | None = None, q: str | None = Query(None, max_length=60),
             db: Session = Depends(get_db)):
    stmt = select(ServiceDef)
    if category_id:
        stmt = stmt.where(ServiceDef.category_id == category_id)
    if q:
        stmt = stmt.where(ServiceDef.name.contains(q))
    return [{"id": s.id, "category_id": s.category_id, "name": s.name, "description": s.description,
             "includes": s.includes, "excludes": s.excludes} for s in db.scalars(stmt.limit(200))]


def _sort_rows(rows: list[dict], sort: Sort | None) -> list[dict]:
    if sort == "price_asc":
        rows.sort(key=lambda r: r["price"])
    elif sort == "price_desc":
        rows.sort(key=lambda r: r["price"], reverse=True)
    elif sort in ("rating_desc", "rating_asc"):
        def key(r):
            p = r["provider"]
            return p["app_rating"] if p["app_rating"] is not None else (p["google_rating"] or 0)
        rows.sort(key=key, reverse=(sort == "rating_desc"))
    return rows


@router.get("/offers")
def offers(
    area_id: int | None = None, service_def_id: int | None = None, category_id: int | None = None,
    brand_id: int | None = None, cylinders: int | None = None, fuel: str | None = None,
    sort: Sort | None = None, limit: int = Query(50, le=100), db: Session = Depends(get_db),
):
    """Workshop prices for a service, across all workshops in the area."""
    stmt = (select(Offer, Partner, ServiceDef)
            .join(Partner, Partner.id == Offer.partner_id)
            .join(ServiceDef, ServiceDef.id == Offer.service_def_id)
            .where(Offer.active.is_(True), Partner.active.is_(True), Partner.kind == "workshop"))
    if area_id:
        stmt = stmt.where(Partner.area_id == area_id)
    if service_def_id:
        stmt = stmt.where(Offer.service_def_id == service_def_id)
    if category_id:
        sub = select(Category.id).where(or_(Category.id == category_id, Category.parent_id == category_id))
        stmt = stmt.where(ServiceDef.category_id.in_(sub))
    if brand_id:
        stmt = stmt.where(or_(Offer.fits_brand_id.is_(None), Offer.fits_brand_id == brand_id))
    if cylinders:
        stmt = stmt.where(or_(Offer.fits_cylinders.is_(None), Offer.fits_cylinders == cylinders))
    if fuel:
        stmt = stmt.where(or_(Offer.fits_fuel.is_(None), Offer.fits_fuel == fuel))
    rows = db.execute(stmt.limit(500)).all()
    ratings = partner_ratings(db, list({p.id for _, p, _ in rows}))
    names = area_names(db)
    out = [{
        "id": o.id, "service_def_id": s.id, "service_name": s.name, "price": o.price,
        "duration_days": o.duration_days, "warranty_days": o.warranty_days,
        "includes": o.includes or s.includes, "excludes": o.excludes or s.excludes,
        "provider": public_partner(p, names, ratings),
    } for o, p, s in rows]
    return _sort_rows(out, sort)[:limit]


@router.get("/offers/for-my-car")
def offers_for_my_car(car_id: int, area_id: int | None = None, service_def_id: int | None = None,
                      sort: Sort | None = None, p: Principal = Depends(current_principal),
                      db: Session = Depends(get_db)):
    """"اعرض لي المناسب لسيارتي": fills the car filters from the customer's saved car."""
    car = db.get(Car, car_id)
    if not car or p.role != "customer" or car.user_id != p.id:
        raise HTTPException(404, "السيارة غير موجودة")
    return offers(area_id=area_id, service_def_id=service_def_id, brand_id=car.brand_id,
                  cylinders=car.cylinders, fuel=car.fuel, sort=sort, db=db)


@router.get("/products")
def products(
    kind: Literal["parts", "tires", "batteries", "oils"], area_id: int | None = None,
    brand: str | None = Query(None, max_length=60), q: str | None = Query(None, max_length=60),
    tire_width: int | None = None, tire_aspect: int | None = None, tire_rim: int | None = None,
    battery_ah: int | None = None, viscosity: str | None = Query(None, max_length=16),
    car_brand_id: int | None = None, car_model_id: int | None = None, car_generation_id: int | None = None,
    sort: Sort | None = None, limit: int = Query(50, le=100), db: Session = Depends(get_db),
):
    stmt = (select(Product, Partner).join(Partner, Partner.id == Product.partner_id)
            .where(Product.active.is_(True), Partner.active.is_(True), Product.kind == kind, Product.stock > 0))
    if area_id:
        stmt = stmt.where(Partner.area_id == area_id)
    if brand:
        stmt = stmt.where(Product.brand == brand)
    if q:
        stmt = stmt.where(or_(Product.name.contains(q), Product.part_number.contains(q)))
    for col, val in ((Product.tire_width, tire_width), (Product.tire_aspect, tire_aspect),
                     (Product.tire_rim, tire_rim), (Product.battery_ah, battery_ah),
                     (Product.viscosity, viscosity)):
        if val is not None:
            stmt = stmt.where(col == val)
    for col, val in ((Product.fits_brand_id, car_brand_id), (Product.fits_model_id, car_model_id),
                     (Product.fits_generation_id, car_generation_id)):
        if val is not None:
            stmt = stmt.where(or_(col.is_(None), col == val))
    rows = db.execute(stmt.limit(500)).all()
    ratings = partner_ratings(db, list({p.id for _, p in rows}))
    names = area_names(db)
    out = [{
        "id": pr.id, "kind": pr.kind, "name": pr.name, "brand": pr.brand, "grade": pr.grade,
        "part_number": pr.part_number, "price": pr.price, "warranty_days": pr.warranty_days,
        "tire_size": f"{pr.tire_width}/{pr.tire_aspect}R{pr.tire_rim}" if pr.tire_width else None,
        "battery_ah": pr.battery_ah, "viscosity": pr.viscosity, "volume_l": pr.volume_l,
        "in_stock": pr.stock > 0, "provider": public_partner(p, names, ratings),
        "image_url": get_storage().url(pr.image_key) if pr.image_key else None,
    } for pr, p in rows]
    return _sort_rows(out, sort)[:limit]


@router.get("/reference")
def reference():
    """Lists for filters and shop dashboards."""
    from .. import catalog_data as D
    return {"tire_brands": D.TIRE_BRANDS, "battery_brands": D.BATTERY_BRANDS, "oil_brands": D.OIL_BRANDS,
            "oil_viscosities": D.OIL_VISCOSITIES, "tire_sizes": D.TIRE_SIZES, "battery_ah": D.BATTERY_AH}


@router.get("/vehicles/brands")
def vehicle_brands(db: Session = Depends(get_db)):
    return [{"id": b.id, "name_ar": b.name_ar, "name_en": b.name_en}
            for b in db.scalars(select(VehicleBrand).order_by(VehicleBrand.sort, VehicleBrand.name_en))]


@router.get("/vehicles/models")
def vehicle_models(brand_id: int, db: Session = Depends(get_db)):
    return [{"id": m.id, "name_ar": m.name_ar, "name_en": m.name_en}
            for m in db.scalars(select(VehicleModel).where(VehicleModel.brand_id == brand_id)
                                .order_by(VehicleModel.name_en))]


@router.get("/vehicles/generations")
def vehicle_generations(model_id: int, db: Session = Depends(get_db)):
    return [{"id": g.id, "year_from": g.year_from, "year_to": g.year_to,
             "label": f"{g.year_from}-{g.year_to}"}
            for g in db.scalars(select(VehicleGeneration).where(VehicleGeneration.model_id == model_id)
                                .order_by(VehicleGeneration.year_from))]
