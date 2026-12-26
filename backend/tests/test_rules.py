from tests.conftest import back_genuine, add_part_photos, login
from tests.test_flow import _car


def _ws_offer(c, code="WR-1001"):
    return next(o for o in c.get("/api/v1/offers").json() if o["provider"]["code"] == code)


WS = {"WR-1001": "0500000001", "WR-1002": "0500000002"}


def test_loyalty_fund_and_partner_net(client):
    cust = login(client, "0551237001")
    car = _car(client, cust)
    off = _ws_offer(client)
    ws = login(client, WS["WR-1001"], role="partner")
    admin = login(client, "0555555555", role="admin")
    before = client.get("/api/v1/admin/stats", headers=admin).json()["loyalty_fund"]
    o = client.post("/api/v1/orders", headers=cust, json={"offer_id": off["id"], "car_id": car}).json()
    assert client.post(f"/api/v1/orders/{o['id']}/confirm", headers=ws).status_code == 200
    add_part_photos(client, ws, o["id"])
    for step in ("deliver", "cash-received"):
        assert client.post(f"/api/v1/orders/{o['id']}/{step}", headers=ws).status_code == 200
    seen = client.get(f"/api/v1/orders/{o['id']}", headers=ws).json()
    assert seen["commission_rate"] == 0.15 and seen["loyalty_rate"] == 0.05 and seen["loyalty"] == round(o["total"] * 0.05, 2)
    after = client.get("/api/v1/admin/stats", headers=admin).json()["loyalty_fund"]
    assert round(after["inflow"] - before["inflow"], 2) == round(o["total"] * 0.05, 2)
    st = client.get("/api/v1/partner/stats", headers=ws).json()
    assert st["net"] == round(st["sales"] - st["commission"] - st["loyalty"] + st["points_payouts_from_terbas"], 2)


def test_shop_rates_and_points(client):
    cust = login(client, "0551237002")
    car = _car(client, cust)
    pr = client.get("/api/v1/products", params={"kind": "tires"}).json()[0]
    o = client.post("/api/v1/orders", headers=cust, json={"product_id": pr["id"], "car_id": car}).json()
    shop = login(client, "0500000010", role="partner")
    for step in ("confirm", "deliver", "cash-received"):
        client.post(f"/api/v1/orders/{o['id']}/{step}", headers=shop)
    seen = client.get(f"/api/v1/orders/{o['id']}", headers=shop).json()
    assert seen["commission_rate"] == 0.06 and seen["loyalty_rate"] == 0.02  # tires count as genuine
    # shops pay 2% into the fund: 1 point per 2.5 SAR
    assert client.get("/api/v1/me/points", headers=cust).json()["balance"] == int(o["total"] / 2.5)
    # commercial parts: 10% + 2%; genuine parts: 6% + 2%
    ps = login(client, "0500000006", role="partner")
    ids = {}
    for grade in ("تجاري", "أصلي"):
        ids[grade] = client.post("/api/v1/partner/products", headers=ps, json={
            "kind": "parts", "name": f"فحمات {grade}", "grade": grade, "price": 200, "stock": 5}).json()["id"]
    back_genuine(client, ps, ids["أصلي"])
    for grade, rate in (("تجاري", 0.10), ("أصلي", 0.06)):
        oo = client.post("/api/v1/orders", headers=cust, json={"product_id": ids[grade], "car_id": car}).json()
        assert client.get(f"/api/v1/orders/{oo['id']}", headers=ps).json()["commission_rate"] == rate


def test_admin_changes_rates_for_new_orders(client):
    admin = login(client, "0555555555", role="admin")
    rows = {r["key"]: r["percent"] for r in client.get("/api/v1/admin/rates", headers=admin).json()}
    expected = {"commission_workshop": 15, "loyalty_workshop": 5, "commission_parts_commercial": 10,
                "commission_genuine": 6, "loyalty_shop": 2, "wallet_bonus": 1, "wallet_bonus_company": 2,
                "wallet_bonus_transfer": 3, "topup_bonus_min": 500, "tow_fee": 120, "tow_driver_share": 100,
                "tow_max_km": 25, "fraud_penalty": 10000}
    assert {k: rows[k] for k in expected} == expected
    assert client.put("/api/v1/admin/rates/wallet_bonus", headers=admin, json={"percent": 4}).status_code == 422
    assert client.put("/api/v1/admin/rates/topup_bonus_min", headers=admin, json={"percent": 1000}).status_code == 200
    assert {r["key"]: r["percent"] for r in client.get("/api/v1/admin/rates", headers=admin).json()}["topup_bonus_min"] == 1000
    client.put("/api/v1/admin/rates/topup_bonus_min", headers=admin, json={"percent": 500})
    cust = login(client, "0551237009")
    car = _car(client, cust)
    old = client.post("/api/v1/orders", headers=cust, json={"offer_id": _ws_offer(client)["id"], "car_id": car}).json()
    assert client.put("/api/v1/admin/rates/commission_workshop", headers=admin, json={"percent": 14}).status_code == 200
    assert client.put("/api/v1/admin/rates/commission_workshop", headers=admin, json={"percent": 90}).status_code == 422
    assert client.put("/api/v1/admin/rates/nope", headers=admin, json={"percent": 1}).status_code == 404
    new = client.post("/api/v1/orders", headers=cust, json={"offer_id": _ws_offer(client)["id"], "car_id": car}).json()
    ws = login(client, WS["WR-1001"], role="partner")
    assert client.get(f"/api/v1/orders/{old['id']}", headers=ws).json()["commission_rate"] == 0.15
    assert client.get(f"/api/v1/orders/{new['id']}", headers=ws).json()["commission_rate"] == 0.14
    client.put("/api/v1/admin/rates/commission_workshop", headers=admin, json={"percent": 15})
    assert client.put("/api/v1/admin/rates/commission_workshop", headers=cust, json={"percent": 1}).status_code in (401, 403)


def test_workshop_cannot_cancel_after_accepting(client):
    cust = login(client, "0551237003")
    car = _car(client, cust)
    ws = login(client, WS["WR-1001"], role="partner")
    admin = login(client, "0555555555", role="admin")
    # rejecting before accepting is fine
    o1 = client.post("/api/v1/orders", headers=cust, json={"offer_id": _ws_offer(client)["id"], "car_id": car}).json()
    assert client.post(f"/api/v1/orders/{o1['id']}/cancel", headers=ws, json={"reason": "مشغولين"}).status_code == 200
    o2 = client.post("/api/v1/orders", headers=cust, json={"offer_id": _ws_offer(client)["id"], "car_id": car}).json()
    client.post(f"/api/v1/orders/{o2['id']}/confirm", headers=ws)
    assert client.post(f"/api/v1/orders/{o2['id']}/cancel", headers=ws, json={}).status_code == 409
    assert client.post(f"/api/v1/orders/{o2['id']}/cancel-request", headers=ws, json={"reason": "القطعة ما توفرت"}).status_code == 201
    assert client.post(f"/api/v1/orders/{o2['id']}/cancel-request", headers=ws, json={"reason": "مرة ثانية"}).status_code == 409
    assert client.get(f"/api/v1/orders/{o2['id']}", headers=ws).json()["cancel_request"]["status"] == "pending"
    reqs = client.get("/api/v1/admin/cancel-requests", headers=admin).json()
    rid = next(r["id"] for r in reqs if r["order_id"] == o2["id"])
    rating_before = _ws_offer(client)["provider"]["commitment_pct"]
    assert client.post(f"/api/v1/admin/cancel-requests/{rid}", headers=admin, json={"approve": True}).status_code == 200
    assert client.get(f"/api/v1/orders/{o2['id']}", headers=cust).json()["status"] == "cancelled"
    after = _ws_offer(client)["provider"]["commitment_pct"]
    assert after is not None and (rating_before is None or after <= rating_before)


def test_no_show_suspends_after_three(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "no_show_wait_hours", 0)
    cust = login(client, "0551237004")
    car = _car(client, cust)
    ws = login(client, WS["WR-1002"], role="partner")
    admin = login(client, "0555555555", role="admin")
    ids = []
    for _ in range(3):
        o = client.post("/api/v1/orders", headers=cust, json={"offer_id": _ws_offer(client, "WR-1002")["id"], "car_id": car}).json()
        assert client.post(f"/api/v1/orders/{o['id']}/no-show", headers=ws).status_code == 409  # not accepted yet
        client.post(f"/api/v1/orders/{o['id']}/confirm", headers=ws)
        r = client.post(f"/api/v1/orders/{o['id']}/no-show", headers=ws)
        assert r.status_code == 200 and r.json()["no_show"] is True and r.json()["status"] == "cancelled"
        ids.append(o["id"])
    me = client.get("/api/v1/me", headers=cust).json()
    assert me["no_shows"] == 3 and me["suspended_until"]
    blocked = client.post("/api/v1/orders", headers=cust, json={"offer_id": _ws_offer(client, "WR-1002")["id"], "car_id": car})
    assert blocked.status_code == 403
    # the admin can take one back, which lifts the suspension
    assert client.post(f"/api/v1/admin/no-shows/{ids[0]}/undo", headers=admin).status_code == 200
    assert client.get("/api/v1/me", headers=cust).json()["suspended_until"] is None
    assert client.post("/api/v1/orders", headers=cust, json={"offer_id": _ws_offer(client, "WR-1002")["id"], "car_id": car}).status_code == 201


def test_points_expire_after_two_years(client):
    from datetime import timedelta
    from app.db import get_engine
    from app.models import PointsEntry, User, utcnow
    from sqlalchemy.orm import Session
    cust = login(client, "0551237010")
    uid = client.get("/api/v1/me", headers=cust).json()["id"]
    with Session(get_engine()) as db:
        db.add_all([PointsEntry(user_id=uid, points=300, kind="earn", reason="قديم", created_at=utcnow() - timedelta(days=800)),
                    PointsEntry(user_id=uid, points=-100, kind="spend", reason="صرف", created_at=utcnow() - timedelta(days=700)),
                    PointsEntry(user_id=uid, points=500, kind="earn", reason="جديد", created_at=utcnow() - timedelta(days=10))])
        db.commit()
    pts = client.get("/api/v1/me/points", headers=cust).json()
    assert pts["balance"] == 500  # 200 old unspent points expired, oldest spent first
    assert pts["next_expiry"]["points"] == 500
    assert client.get("/api/v1/me/points", headers=cust).json()["balance"] == 500  # expires once


def test_cheap_reward_cost_follows_labor(client):
    cust = login(client, "0551237011")
    car = _car(client, cust)
    rewards = client.get("/api/v1/me/rewards", headers=cust, params={"car_id": car}).json()
    oil = next(r for r in rewards if r["service_name"] == "تغيير زيت المحرك")
    assert oil["easy"] is True and rewards[0]["easy"] is True
    assert round(20 * oil["points_per_sar"]) == 200  # 20 SAR labor = 200 points
