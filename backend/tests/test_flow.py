from datetime import timedelta

from sqlalchemy.orm import Session

from app import db as dbmod
from app.models import Order
from tests.conftest import add_part_photos, login


def _car(c, h, brand="Toyota"):
    brands = c.get("/api/v1/vehicles/brands").json()
    b = next(x for x in brands if x["name_en"] == brand)
    m = c.get("/api/v1/vehicles/models", params={"brand_id": b["id"]}).json()[0]
    g = c.get("/api/v1/vehicles/generations", params={"model_id": m["id"]}).json()[-1]
    r = c.post("/api/v1/me/cars", headers=h, json={"brand_id": b["id"], "model_id": m["id"], "generation_id": g["id"],
                                                    "year": g["year_from"], "cylinders": 4, "fuel": "petrol"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _offer(c, name="تغيير فحمات أمامية", sort="price_asc"):
    svc = next(s for s in c.get("/api/v1/services", params={"q": name}).json() if s["name"] == name)
    return c.get("/api/v1/offers", params={"service_def_id": svc["id"], "sort": sort}).json()


def test_catalog_hides_partner_identity(client):
    offers = _offer(client)
    assert [o["price"] for o in offers] == sorted(o["price"] for o in offers)
    text = str(offers) + str(client.get("/api/v1/products", params={"kind": "tires"}).json())
    assert "تجريبي" not in text and "+9665" not in text  # legal names / phones never leak
    assert len(client.get("/api/v1/vehicles/brands").json()) >= 34


def test_full_order_points_review_and_chat(client):
    cust = login(client, "0551230001")
    car = _car(client, cust)
    offer = _offer(client)[0]
    r = client.post("/api/v1/orders", headers=cust, json={"offer_id": offer["id"], "car_id": car})
    assert r.status_code == 201, r.text
    oid = r.json()["id"]
    assert "provider_map_url" not in r.json()

    part = login(client, "0500000002", role="partner")  # WR-1002 has the cheapest pads offer
    other = login(client, "0500000001", role="partner")
    assert client.post(f"/api/v1/orders/{oid}/confirm", headers=other).status_code == 404  # not their order
    assert client.post(f"/api/v1/orders/{oid}/deliver", headers=part).status_code == 409  # must confirm first
    assert client.post(f"/api/v1/orders/{oid}/confirm", headers=part).status_code == 200

    m = client.post(f"/api/v1/orders/{oid}/messages", headers=cust, json={"body": "كلمني على 0551234567 او wa.me/9665"})
    assert "0551234567" not in m.json()["body"] and "wa.me" not in m.json()["body"]
    assert len(client.get(f"/api/v1/orders/{oid}/messages", headers=part).json()) == 1
    stranger = login(client, "0551230002")
    assert client.get(f"/api/v1/orders/{oid}/messages", headers=stranger).status_code == 404

    assert client.post(f"/api/v1/orders/{oid}/review", headers=cust,
                       json={"dealing": 5, "quality": 5, "timeliness": 4}).status_code == 409  # not delivered yet
    client.post(f"/api/v1/orders/{oid}/start", headers=part)
    # brake pads are a part replacement: no delivery without the 4 photos
    assert client.post(f"/api/v1/orders/{oid}/deliver", headers=part).status_code == 409
    add_part_photos(client, part, oid)
    seen = client.get(f"/api/v1/orders/{oid}", headers=cust).json()
    assert seen["photos_required"] is True and set(seen["photos"]) == {"old_before", "old_after", "new_before", "new_after"}
    assert client.post(f"/api/v1/orders/{oid}/deliver", headers=part).status_code == 200
    assert client.get("/api/v1/me/points", headers=cust).json()["balance"] == 0  # unpaid: no points yet
    assert client.post(f"/api/v1/orders/{oid}/cash-received", headers=part).status_code == 200
    assert client.get("/api/v1/me/points", headers=cust).json()["balance"] == int(offer["price"])  # 1 point per SAR at workshops
    assert client.post(f"/api/v1/orders/{oid}/review", headers=cust,
                       json={"dealing": 5, "quality": 5, "timeliness": 4}).status_code == 201

    admin = login(client, "0555555555", role="admin")
    assert any(c["order_id"] == oid for c in client.get("/api/v1/admin/conversations", headers=admin).json())
    assert client.get(f"/api/v1/orders/{oid}/messages", headers=admin).status_code == 200

    # warranty review opens only after the warranty ends
    assert client.post(f"/api/v1/orders/{oid}/warranty-review", headers=cust,
                       json={"needed_warranty": False}).status_code == 409
    with Session(dbmod.get_engine()) as s:
        o = s.get(Order, oid)
        o.delivered_at = o.delivered_at - timedelta(days=o.warranty_days + 1)
        s.commit()
    assert client.post(f"/api/v1/orders/{oid}/warranty-review", headers=cust,
                       json={"needed_warranty": True, "honored": True}).status_code == 201
    pr = client.get("/api/v1/offers", params={"service_def_id": offer["service_def_id"]}).json()
    assert any(o["provider"]["app_rating"] for o in pr)


def test_tiers_bonus(client):
    cust = login(client, "0551230003")
    car = _car(client, cust)
    big = _offer(client, "توضيب مكينة")[0]  # 2500
    part = login(client, "0500000002", role="partner")
    for i in range(2):
        oid = client.post("/api/v1/orders", headers=cust, json={"offer_id": big["id"], "car_id": car}).json()["id"]
        for step in ("confirm", "start", "deliver", "cash-received"):
            client.post(f"/api/v1/orders/{oid}/{step}", headers=part)
    pts = client.get("/api/v1/me/points", headers=cust).json()
    # first 2500 at normal (2500), second 2500 still normal (spend before it 2500 < 3000) -> 5000
    assert pts["balance"] == 5000 and pts["tier"] == "silver"
    oid = client.post("/api/v1/orders", headers=cust, json={"offer_id": big["id"], "car_id": car}).json()["id"]
    for step in ("confirm", "start", "deliver", "cash-received"):
        client.post(f"/api/v1/orders/{oid}/{step}", headers=part)
    assert client.get("/api/v1/me/points", headers=cust).json()["balance"] == 5000 + 2750  # silver +10%


def test_redeem_points_and_refund_on_cancel(client):
    cust = login(client, "0551230004")
    car = _car(client, cust)
    admin = login(client, "0555555555", role="admin")
    rewards = client.get("/api/v1/me/rewards", headers=cust, params={"car_id": car}).json()
    pads = next(r for r in rewards if r["service_name"] == "تغيير فحمات أمامية")
    assert pads["affordable"] is False
    offer = _offer(client)[0]
    r = client.post("/api/v1/orders", headers=cust, json={"offer_id": offer["id"], "car_id": car, "use_points": True})
    assert r.status_code == 422  # not enough points
    # give points via a big paid order
    big = _offer(client, "توضيب مكينة")[0]
    part = login(client, "0500000002", role="partner")
    oid = client.post("/api/v1/orders", headers=cust, json={"offer_id": big["id"], "car_id": car}).json()["id"]
    for step in ("confirm", "start", "deliver", "cash-received"):
        client.post(f"/api/v1/orders/{oid}/{step}", headers=part)
    bal = client.get("/api/v1/me/points", headers=cust).json()["balance"]
    r = client.post("/api/v1/orders", headers=cust, json={"offer_id": offer["id"], "car_id": car, "use_points": True})
    assert r.status_code == 201 and r.json()["total"] == 0
    # cost follows the workshop's labor price so the loyalty fund always covers its half
    import math
    cost = max(pads["points_cost"], math.ceil(offer["price"] * pads["points_per_sar"] - 1e-6))
    assert cost > pads["points_cost"]
    assert client.get("/api/v1/me/points", headers=cust).json()["balance"] == bal - cost
    st = client.get("/api/v1/partner/stats", headers=part).json()
    assert client.post(f"/api/v1/orders/{r.json()['id']}/cancel", headers=cust, json={}).status_code == 200
    assert client.get("/api/v1/me/points", headers=cust).json()["balance"] == bal
    assert st["sales"] == 2500
    assert client.get("/api/v1/admin/stats", headers=admin).status_code == 200


def test_brand_specific_reward_price(client):
    cust = login(client, "0551230005")
    lr = _car(client, cust, brand="Land Rover")
    admin = login(client, "0555555555", role="admin")
    svc = next(s for s in client.get("/api/v1/services", params={"q": "فحمات أمامية"}).json())
    brand = next(b for b in client.get("/api/v1/vehicles/brands").json() if b["name_en"] == "Land Rover")
    assert client.post("/api/v1/admin/rewards", headers=admin,
                       json={"service_def_id": svc["id"], "brand_id": brand["id"], "points_cost": 250}).status_code == 201
    rewards = client.get("/api/v1/me/rewards", headers=cust, params={"car_id": lr}).json()
    assert next(r for r in rewards if r["service_def_id"] == svc["id"])["points_cost"] == 250


def test_product_stock_and_delivery(client):
    cust = login(client, "0551230006")
    car = _car(client, cust)
    tire = client.get("/api/v1/products", params={"kind": "tires", "tire_width": 265, "tire_rim": 17}).json()[0]
    r = client.post("/api/v1/orders", headers=cust, json={"product_id": tire["id"], "car_id": car, "quantity": 4,
                                                           "delivery_option": "to_customer"})
    assert r.status_code == 422  # address required
    r = client.post("/api/v1/orders", headers=cust, json={"product_id": tire["id"], "car_id": car, "quantity": 4,
                                                           "delivery_option": "to_customer",
                                                           "delivery_address": "حي العريجاء، شارع 12"})
    assert r.status_code == 201 and r.json()["total"] == 4 * 420 + 35
    shop = login(client, "0500000010", role="partner")
    oid = r.json()["id"]
    assert "delivery_address" not in client.get(f"/api/v1/orders/{oid}", headers=shop).json()  # hidden until confirm
    client.post(f"/api/v1/orders/{oid}/confirm", headers=shop)
    assert client.get(f"/api/v1/orders/{oid}", headers=shop).json()["delivery_address"].startswith("حي")
    r = client.post("/api/v1/orders", headers=cust, json={"product_id": tire["id"], "car_id": car, "quantity": 5})
    assert r.status_code == 409  # only 4 left


def test_partner_cannot_edit_others(client):
    a = login(client, "0500000001", role="partner")
    b = login(client, "0500000002", role="partner")
    oid = client.get("/api/v1/partner/offers", headers=a).json()[0]["id"]
    body = {"service_def_id": 1, "price": 1}
    assert client.put(f"/api/v1/partner/offers/{oid}", headers=b, json=body).status_code == 404
    assert client.delete(f"/api/v1/partner/offers/{oid}", headers=b).status_code == 404


def test_account_deletion(client):
    cust = login(client, "0551230007")
    car = _car(client, cust)
    offer = _offer(client)[0]
    oid = client.post("/api/v1/orders", headers=cust, json={"offer_id": offer["id"], "car_id": car}).json()["id"]
    assert client.delete("/api/v1/me", headers=cust).status_code == 409  # open order
    client.post(f"/api/v1/orders/{oid}/cancel", headers=cust, json={})
    assert client.delete("/api/v1/me", headers=cust).status_code == 200
    assert client.get("/api/v1/me", headers=cust).status_code == 401


def test_me_keeps_user_name(client):
    h = login(client, "0551230008", name="سعد")
    me = client.get("/api/v1/me", headers=h).json()
    assert me["name"] == "سعد" and me["tier_name"] == "عادي"


def test_open_orders_cap(client):
    cust = login(client, "0551230009")
    car = _car(client, cust)
    offer = _offer(client)[0]
    for _ in range(10):
        assert client.post("/api/v1/orders", headers=cust, json={"offer_id": offer["id"], "car_id": car}).status_code == 201
    assert client.post("/api/v1/orders", headers=cust, json={"offer_id": offer["id"], "car_id": car}).status_code == 429


def test_report_chat_abuse(client):
    cust = login(client, "0551230010")
    car = _car(client, cust)
    oid = client.post("/api/v1/orders", headers=cust, json={"offer_id": _offer(client)[0]["id"], "car_id": car}).json()["id"]
    assert client.post(f"/api/v1/orders/{oid}/report", headers=cust, json={"reason": "كلام مسيء"}).status_code == 201
    stranger = login(client, "0551230011")
    assert client.post(f"/api/v1/orders/{oid}/report", headers=stranger, json={"reason": "xxx"}).status_code == 404
    admin = login(client, "0555555555", role="admin")
    assert client.get("/api/v1/admin/reports", headers=admin).json()[0]["order_id"] == oid


def test_addons_flow(client):
    cust = login(client, "0551230012")
    car = _car(client, cust)
    offer = _offer(client)[0]
    oid = client.post("/api/v1/orders", headers=cust, json={"offer_id": offer["id"], "car_id": car}).json()["id"]
    part = login(client, "0500000002", role="partner")
    body = {"kind": "parts", "title": "هوبات أمامية", "price": 300, "reason": "الهوبات ممسوحة"}
    assert client.post(f"/api/v1/orders/{oid}/addons", headers=part, json=body).status_code == 409  # not confirmed yet
    client.post(f"/api/v1/orders/{oid}/confirm", headers=part)
    a1 = client.post(f"/api/v1/orders/{oid}/addons", headers=part, json=body).json()["addons"][0]["id"]
    a2 = client.post(f"/api/v1/orders/{oid}/addons", headers=part,
                     json={"kind": "labor", "title": "خرط", "price": 80}).json()["addons"][1]["id"]
    # partner can't accept its own addon; another customer can't see it
    assert client.post(f"/api/v1/orders/{oid}/addons/{a1}/accept", headers=part).status_code == 403
    other = login(client, "0551230013")
    assert client.post(f"/api/v1/orders/{oid}/addons/{a1}/accept", headers=other).status_code == 404
    r = client.post(f"/api/v1/orders/{oid}/addons/{a1}/accept", headers=cust).json()
    assert r["total"] == offer["price"] + 300 and r["parts_price"] == 300
    r = client.post(f"/api/v1/orders/{oid}/addons/{a2}/reject", headers=cust).json()
    assert r["total"] == offer["price"] + 300
    assert client.post(f"/api/v1/orders/{oid}/addons/{a1}/reject", headers=cust).status_code == 409  # already decided
    add_part_photos(client, part, oid)
    for step in ("start", "deliver", "cash-received"):
        client.post(f"/api/v1/orders/{oid}/{step}", headers=part)
    assert client.get("/api/v1/me/points", headers=cust).json()["balance"] == int(offer["price"] + 300)
