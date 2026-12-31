"""Load the starting catalog. Safe to run more than once. Demo partners only with --demo (never in prod).

    python -m app.seed            # areas, categories, services, vehicles, rewards
    python -m app.seed --demo     # + demo partners, offers, products (dev only)
    python -m app.seed --admin +9665XXXXXXXX   # mark a phone as admin
"""
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import catalog_data as D
from . import fit_data as FIT
from .config import get_settings
from .db import Base, get_engine
from .models import (
    Area, Category, Offer, Partner, Product, Reward, ServiceDef, User, VehicleBrand, VehicleGeneration,
    VehicleModel,
)
from .security import normalize_phone


def seed_catalog(db: Session) -> None:
    for name in D.AREAS:
        if not db.scalar(select(Area).where(Area.name == name)):
            db.add(Area(name=name))
    for i, (slug, name, icon, leaves) in enumerate(D.CATEGORIES, 1):
        root = db.scalar(select(Category).where(Category.slug == slug))
        if not root:
            root = Category(slug=slug, name=name, icon=icon, sort=i)
            db.add(root)
            db.flush()
        for j, (lslug, lname) in enumerate(leaves, 1):
            if not db.scalar(select(Category).where(Category.slug == lslug)):
                db.add(Category(slug=lslug, name=lname, parent_id=root.id, sort=j))
    db.flush()
    for sd in db.scalars(select(ServiceDef)):
        sd.part_replacement = D.is_part_replacement(sd.name)
    for leaf, name, desc, inc, exc in D.SERVICES:
        if not db.scalar(select(ServiceDef).where(ServiceDef.name == name)):
            cat = db.scalar(select(Category).where(Category.slug == leaf))
            db.add(ServiceDef(category_id=cat.id, name=name, description=desc, includes=inc, excludes=exc,
                              part_replacement=D.is_part_replacement(name)))
    for i, (ar, en, models) in enumerate(D.VEHICLES, 1):
        b = db.scalar(select(VehicleBrand).where(VehicleBrand.name_ar == ar))
        if not b:
            b = VehicleBrand(name_ar=ar, name_en=en, sort=i)
            db.add(b)
            db.flush()
        b.group = D.BRAND_GROUP.get(en, "")
        for mar, men, gens in models:
            m = db.scalar(select(VehicleModel).where(VehicleModel.brand_id == b.id, VehicleModel.name_en == men))
            if not m:
                m = VehicleModel(brand_id=b.id, name_ar=mar, name_en=men)
                db.add(m)
                db.flush()
            have = {(g.year_from, g.year_to): g for g in
                    db.scalars(select(VehicleGeneration).where(VehicleGeneration.model_id == m.id))}
            for y1, y2 in gens:  # older generations added to the list later reach existing databases too
                g = have.get((y1, y2))
                if not g:
                    g = VehicleGeneration(model_id=m.id, year_from=y1, year_to=y2)
                    db.add(g)
                sizes = FIT.T.get((en, men, y1, y2))
                if sizes and (not g.tire_source or g.tire_source == FIT.SRC):
                    g.tire_sizes, g.tire_source = sizes, FIT.SRC
    db.flush()
    for sname, cost in D.DEFAULT_REWARDS:
        sd = db.scalar(select(ServiceDef).where(ServiceDef.name == sname))
        if sd and not db.scalar(select(Reward).where(Reward.service_def_id == sd.id, Reward.brand_id.is_(None))):
            db.add(Reward(service_def_id=sd.id, points_cost=cost))
    db.commit()


def seed_demo(db: Session) -> None:
    if not get_settings().is_dev:
        raise SystemExit("demo data is for dev only")
    if db.scalar(select(Partner).limit(1)):
        return
    area = db.scalar(select(Area).where(Area.name == D.AREAS[0]))
    demo = [("workshop", "WR-1001", "ورشة تجريبية 1", "+966500000001", 4.6),
            ("workshop", "WR-1002", "ورشة تجريبية 2", "+966500000002", 4.4),
            ("parts", "PR-1001", "محل قطع تجريبي", "+966500000006", 4.5),
            ("tires", "TY-1001", "محل كفرات تجريبي", "+966500000010", 4.5)]
    ps = {}
    for kind, code, name, phone, gr in demo:
        p = Partner(kind=kind, code=code, legal_name=name, phone=phone, area_id=area.id, google_rating=gr)
        db.add(p)
        ps[code] = p
    db.flush()
    sd = {s.name: s.id for s in db.scalars(select(ServiceDef))}
    for code, sname, price, days, war in [("WR-1001", "تغيير فحمات أمامية", 150, 1, 180),
                                          ("WR-1002", "تغيير فحمات أمامية", 120, 1, 90),
                                          ("WR-1001", "تصفية مكينة", 250, 1, 30),
                                          ("WR-1002", "توضيب مكينة", 2500, 5, 180)]:
        db.add(Offer(partner_id=ps[code].id, service_def_id=sd[sname], price=price, duration_days=days,
                     warranty_days=war))
    db.add(Product(partner_id=ps["TY-1001"].id, kind="tires", name="هانكوك Ventus", brand="هانكوك", price=420,
                   tire_width=265, tire_aspect=65, tire_rim=17, warranty_days=365, stock=8))
    db.add(Product(partner_id=ps["PR-1001"].id, kind="parts", name="فلتر زيت تويوتا أصلي", brand="تويوتا",
                   grade="أصلي", part_number="90915-YZZD2", price=45, stock=30))
    db.commit()


def make_admin(db: Session, phone: str) -> None:
    phone = normalize_phone(phone)
    u = db.scalar(select(User).where(User.phone == phone))
    if not u:
        u = User(phone=phone, name="Admin")
        db.add(u)
    u.is_admin = True
    db.commit()


if __name__ == "__main__":
    Base.metadata.create_all(get_engine())
    with Session(get_engine()) as db:
        seed_catalog(db)
        if "--demo" in sys.argv:
            seed_demo(db)
        if "--admin" in sys.argv:
            make_admin(db, sys.argv[sys.argv.index("--admin") + 1])
    print("seeded")
