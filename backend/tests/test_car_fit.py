""""سيارتي مو موجودة" and "المناسب لسيارتي" for parts, batteries and tires."""
from sqlalchemy.orm import Session

from app.db import get_engine
from app.models import VehicleGeneration
from tests.conftest import login
from tests.test_flow import _car

V = "/api/v1"


def _admin(c):
    return login(c, "0555555555", role="admin")


def test_unlisted_car_waits_for_the_admin_then_joins_the_catalog(client):
    cust = login(client, "0551500001")
    r = client.post(f"{V}/me/cars", headers=cust, json={"custom_make": "Jetour", "custom_model": "Dashing", "year": 2024,
                                                        "cylinders": 4, "fuel": "petrol"})
    assert r.status_code == 201, r.text
    toyota = next(b for b in client.get(f"{V}/vehicles/brands").json() if b["name_en"] == "Toyota")
    r2 = client.post(f"{V}/me/cars", headers=cust, json={"brand_id": toyota["id"], "custom_model": "Prado TX", "year": 2001,
                                                         "cylinders": 6, "fuel": "petrol"})
    assert r2.status_code == 201
    # nothing typed: refused
    assert client.post(f"{V}/me/cars", headers=cust, json={"year": 2024, "cylinders": 4, "fuel": "petrol"}).status_code == 422
    cars = client.get(f"{V}/me/cars", headers=cust).json()
    jet = next(c for c in cars if c["id"] == r.json()["id"])
    assert not jet["listed"] and "Jetour Dashing" in jet["label"] and not jet["fit"]["battery_confirmed"]
    # the workshop list still works for it, at the general prices
    assert client.get(f"{V}/offers/for-my-car", headers=cust, params={"car_id": jet["id"]}).status_code == 200
    a = _admin(client)
    rows = client.get(f"{V}/admin/unlisted-cars", headers=a).json()
    row = next(x for x in rows if x["model"] == "Dashing")
    assert row["cars"] == 1 and row["years"] == [2024] and row["brand_id"] is None
    added = client.post(f"{V}/admin/vehicles", headers=a, json={
        "car_ids": row["car_ids"], "brand_ar": "جيتور", "brand_en": "Jetour", "model_ar": "داشينج", "model_en": "Dashing",
        "year_from": 2023, "year_to": 2026}).json()
    assert added["cars_moved"] == 1
    jet = next(c for c in client.get(f"{V}/me/cars", headers=cust).json() if c["id"] == r.json()["id"])
    assert jet["listed"] and jet["model_id"] == added["model_id"]
    assert "Dashing" not in [x["model"] for x in client.get(f"{V}/admin/unlisted-cars", headers=a).json()]


def test_my_car_filters_batteries_and_tires_by_its_sourced_sizes(client):
    cust = login(client, "0551500002")
    car_id = _car(client, cust)
    car = next(c for c in client.get(f"{V}/me/cars", headers=cust).json() if c["id"] == car_id)
    with Session(get_engine()) as db:
        g = db.get(VehicleGeneration, car["generation_id"])
        g.battery_group, g.battery_ah, g.battery_source = "DIN75", 75, "test source"
        g.tire_sizes, g.tire_source = "215/55R17,225/45R18", "test source"
        db.commit()
    fit = next(c for c in client.get(f"{V}/me/cars", headers=cust).json() if c["id"] == car_id)["fit"]
    assert fit["battery_confirmed"] and fit["tire_sizes"] == ["215/55R17", "225/45R18"]
    bat = login(client, "0500000010", role="partner")
    mk = lambda **kw: client.post(f"{V}/partner/products", headers=bat, json={"name": "x", "price": 300, "stock": 3, **kw})
    ok1 = mk(kind="batteries", battery_group="DIN75", battery_ah=75).json()["id"]
    ok2 = mk(kind="batteries", battery_ah=75).json()["id"]  # no size code: matched by Ah
    no1 = mk(kind="batteries", battery_group="DIN100", battery_ah=100).json()["id"]
    t1 = mk(kind="tires", tire_width=225, tire_aspect=45, tire_rim=18).json()["id"]
    t2 = mk(kind="tires", tire_width=265, tire_aspect=65, tire_rim=17).json()["id"]
    ids = {p["id"] for p in client.get(f"{V}/products", params={"kind": "batteries", "battery_group": "DIN75", "car_battery_ah": 75}).json()}
    assert ok1 in ids and ok2 in ids and no1 not in ids
    ids = {p["id"] for p in client.get(f"{V}/products", params={"kind": "tires", "tire_sizes": ",".join(fit["tire_sizes"])}).json()}
    assert t1 in ids and t2 not in ids


def test_parts_fit_only_leaves_out_parts_with_no_fit(client):
    cust = login(client, "0551500003")
    car_id = _car(client, cust)
    car = next(c for c in client.get(f"{V}/me/cars", headers=cust).json() if c["id"] == car_id)
    shop = login(client, "0500000006", role="partner")
    fits = client.post(f"{V}/partner/products", headers=shop, json={"kind": "parts", "name": "فحمات", "price": 100, "stock": 2,
                                                                    "fits_model_id": car["model_id"]}).json()["id"]
    loose = client.post(f"{V}/partner/products", headers=shop, json={"kind": "parts", "name": "قطعة", "price": 100,
                                                                     "stock": 2}).json()["id"]
    ids = {p["id"] for p in client.get(f"{V}/products", params={"kind": "parts", "car_brand_id": car["brand_id"],
                                                                     "car_model_id": car["model_id"], "fit_only": True}).json()}
    assert fits in ids and loose not in ids
