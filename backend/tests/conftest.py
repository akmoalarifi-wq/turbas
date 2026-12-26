import os

os.environ["TERBAS_ENV"] = "test"
TEST_DB = os.environ.get("TERBAS_TEST_DATABASE_URL", "sqlite://")
os.environ["TERBAS_DATABASE_URL"] = TEST_DB
os.environ["TERBAS_SMS_PROVIDER"] = "console"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import db as dbmod  # noqa: E402
from app.db import Base  # noqa: E402
from app.sms import ConsoleSms  # noqa: E402


@pytest.fixture()
def client():
    engine = dbmod.init_engine(TEST_DB)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    from app.seed import make_admin, seed_catalog, seed_demo
    with Session(engine) as s:
        seed_catalog(s)
        seed_demo(s)
        make_admin(s, "0555555555")
    ConsoleSms.outbox.clear()
    from app.main import create_app
    with TestClient(create_app()) as c:
        yield c
    Base.metadata.drop_all(engine)


def last_code() -> str:
    return ConsoleSms.outbox[-1][1].split(":")[1].split()[0]


def login(c, phone, role="customer", name="عبدالرحمن"):
    r = c.post("/api/v1/auth/otp/request", json={"phone": phone, "role": role})
    assert r.status_code == 200, r.text
    r = c.post("/api/v1/auth/otp/verify", json={"phone": phone, "role": role, "code": last_code(), "name": name})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(autouse=True)
def _media(tmp_path, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "media_dir", str(tmp_path / "media"))


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def add_part_photos(c, partner_headers, order_id):
    """The 4 photos a part replacement needs before it can be delivered."""
    for kind in ("old_before", "old_after", "new_before", "new_after"):
        r = c.post(f"/api/v1/orders/{order_id}/photos/{kind}", headers=partner_headers,
                   files={"file": ("p.png", PNG, "image/png")})
        assert r.status_code == 201, r.text


def back_genuine(c, shop_headers, product_id, quantity=10):
    """A shop accepts the genuine-parts terms, uploads a dealer invoice for the part, and the admin approves it."""
    assert c.post("/api/v1/partner/genuine/terms", headers=shop_headers).status_code == 200
    r = c.post("/api/v1/partner/genuine/invoices", headers=shop_headers, files={"file": ("inv.png", PNG, "image/png")},
               data={"product_id": str(product_id), "quantity": str(quantity), "supplier_name": "وكيل تويوتا",
                     "supplier_vat": "300000000000003"})
    assert r.status_code == 201, r.text
    admin = login(c, "0555555555", role="admin")
    assert c.post(f"/api/v1/admin/genuine-invoices/{r.json()['id']}", headers=admin, json={"approve": True}).status_code == 200
