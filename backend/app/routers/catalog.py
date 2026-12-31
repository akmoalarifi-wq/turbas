import re
"""Public browsing: areas, sections, categories, workshop offers, products, vehicles, promotions.
No partner legal name or phone ever leaves these endpoints."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import false, func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    Area, Car, Category, Offer, Partner, Product, Promotion, ServiceDef, VehicleBrand, VehicleGeneration,
    VehicleModel, utcnow,
)
from ..security import Principal, current_principal
from ..services import area_names, brand_group, car_owner_ok, offer_fit, partner_ratings, public_partner, rates, shown_grade, shown_name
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
    r = rates(db)
    return {
        "tow": {"fee": r["tow_fee"], "round_fee": r["tow_fee_round"], "hyd_fee": r["tow_fee_hyd"],
                "hyd_round_fee": r["tow_fee_hyd_round"], "max_km": r["tow_max_km"]},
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
    brand_id: int | None = None, model_id: int | None = None, cylinders: int | None = None, fuel: str | None = None,
    sort: Sort | None = None, limit: int = Query(50, le=100), db: Session = Depends(get_db),
):
    """Workshop prices for a service, across all workshops in the area.
    With a car (brand/model): each workshop's price for that car. Without: its general price, or "from" the lowest."""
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
    rows = db.execute(stmt.limit(2000)).all()
    for_car = brand_id is not None or model_id is not None
    if model_id and not brand_id:
        m = db.get(VehicleModel, model_id)
        brand_id = m.brand_id if m else None
    group = brand_group(db, brand_id)
    groups: dict[tuple[int, int], list] = {}
    for o, p, s in rows:
        if for_car:
            sc = offer_fit(o, brand_id, model_id, group, cylinders, fuel)
        else:  # no car: every variant counts toward "from"; 0 marks the all-cars price
            narrow = o.fits_model_id or o.fits_brand_id or o.fits_group or o.fits_cylinders is not None or o.fits_fuel
            sc = 1 if narrow else 0
        if sc is not None:
            groups.setdefault((p.id, s.id), []).append((sc, o, p, s))
    ratings = partner_ratings(db, list({k[0] for k in groups}))
    names = area_names(db)
    out = []
    for variants in groups.values():
        if for_car:
            _, o, p, s = max(variants, key=lambda t: (t[0], -t[1].id))
            price, price_from = o.price, False
        else:
            general = [v for v in variants if v[0] == 0]
            _, o, p, s = general[0] if general else min(variants, key=lambda t: t[1].price)
            price_from = len({v[1].price for v in variants}) > 1 or not general
            price = min(v[1].price for v in variants) if price_from else o.price
        out.append({
            "id": o.id, "service_def_id": s.id, "service_name": s.name,
            "price": price, "price_from": price_from, "for_car": for_car,
            "duration_days": o.duration_days, "warranty_days": o.warranty_days,
            "includes": o.includes or s.includes, "excludes": o.excludes or s.excludes,
            "provider": public_partner(p, names, ratings),
        })
    return _sort_rows(out, sort)[:limit]


@router.get("/offers/for-my-car")
def offers_for_my_car(car_id: int, area_id: int | None = None, service_def_id: int | None = None,
                      sort: Sort | None = None, p: Principal = Depends(current_principal),
                      db: Session = Depends(get_db)):
    """"اعرض لي المناسب لسيارتي": each workshop's price for the customer's saved car."""
    car = db.get(Car, car_id)
    if p.role != "customer" or not car_owner_ok(db, car, p.id):
        raise HTTPException(404, "السيارة غير موجودة")
    return offers(area_id=area_id, service_def_id=service_def_id, category_id=None, brand_id=car.brand_id,
                  model_id=car.model_id, cylinders=car.cylinders, fuel=car.fuel, sort=sort, limit=50, db=db)


@router.get("/car-groups")
def car_groups():
    from .. import catalog_data as D
    return [{"id": k, "name": v} for k, v in D.CAR_GROUPS]


@router.get("/products")
def products(
    kind: Literal["parts", "tires", "batteries", "oils"], area_id: int | None = None,
    brand: str | None = Query(None, max_length=60), q: str | None = Query(None, max_length=60),
    tire_width: int | None = None, tire_aspect: int | None = None, tire_rim: int | None = None,
    battery_ah: int | None = None, viscosity: str | None = Query(None, max_length=16),
    car_brand_id: int | None = None, car_model_id: int | None = None, car_generation_id: int | None = None,
    battery_group: str | None = Query(None, max_length=20), car_battery_ah: int | None = None, tire_sizes: str | None = Query(None, max_length=200),
    fit_only: bool = False,
    sort: Sort | None = None, limit: int = Query(50, le=100), db: Session = Depends(get_db),
):
    """fit_only is "المناسب لسيارتي" for parts: only what the shop marked as fitting this make or model, never
    parts with no fit at all. Batteries match the car's size code (or, where the shop gave none, its Ah), tires
    any of the car's sizes."""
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
    if fit_only:
        stmt = stmt.where(or_(Product.fits_brand_id.is_not(None), Product.fits_model_id.is_not(None),
                              Product.fits_generation_id.is_not(None)))
    if battery_group:
        g = battery_group.strip().upper()
        stmt = stmt.where(or_(func.upper(Product.battery_group) == g,
                              (Product.battery_group == "") & (Product.battery_ah == car_battery_ah) if car_battery_ah else false()))
    elif car_battery_ah:
        stmt = stmt.where(Product.battery_ah == car_battery_ah)
    if tire_sizes:
        sizes = []
        for t in tire_sizes.split(",")[:6]:
            m = re.fullmatch(r"\s*(\d{3})/(\d{2})Z?R(\d{2})\s*", t.upper())
            if m:
                sizes.append((Product.tire_width == int(m[1])) & (Product.tire_aspect == int(m[2])) &
                             (Product.tire_rim == int(m[3])))
        if sizes:
            stmt = stmt.where(or_(*sizes))
    rows = db.execute(stmt.limit(500)).all()
    ratings = partner_ratings(db, list({p.id for _, p in rows}))
    names = area_names(db)
    out = [{
        "id": pr.id, "kind": pr.kind, "name": shown_name(db, pr), "brand": pr.brand, "grade": shown_grade(db, pr),
        "part_number": pr.part_number, "price": pr.price, "warranty_days": pr.warranty_days,
        "tire_size": f"{pr.tire_width}/{pr.tire_aspect}R{pr.tire_rim}" if pr.tire_width else None,
        "battery_ah": pr.battery_ah, "battery_group": pr.battery_group, "viscosity": pr.viscosity, "volume_l": pr.volume_l,
        "in_stock": pr.stock > 0, "provider": public_partner(p, names, ratings),
        "image_url": get_storage().url(pr.image_key) if pr.image_key else None,
    } for pr, p in rows]
    return _sort_rows(out, sort)[:limit]


@router.get("/products/{product_id}")
def product_price(product_id: int, db: Session = Depends(get_db)):
    """The price right now, for the order screen when it changed since the list was opened."""
    x = db.get(Product, product_id)
    if not x or not x.active or not db.get(Partner, x.partner_id).active:
        raise HTTPException(404, "المنتج غير متاح")
    return {"id": x.id, "price": x.price, "in_stock": x.stock > 0, "name": shown_name(db, x), "grade": shown_grade(db, x)}


@router.get("/reference")
def reference():
    """Lists for filters and shop dashboards."""
    from .. import catalog_data as D
    return {"tire_brands": D.TIRE_BRANDS, "battery_brands": D.BATTERY_BRANDS, "oil_brands": D.OIL_BRANDS,
            "oil_viscosities": D.OIL_VISCOSITIES, "tire_sizes": D.TIRE_SIZES, "battery_ah": D.BATTERY_AH}


@router.get("/vehicles/brands")
def vehicle_brands(db: Session = Depends(get_db)):
    return [{"id": b.id, "name_ar": b.name_ar, "name_en": b.name_en, "group": b.group}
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
