from tests.conftest import login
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
    for step in ("confirm", "deliver", "cash-received"):
        assert client.post(f"/api/v1/orders/{o['id']}/{step}", headers=ws).status_code == 200
    seen = client.get(f"/api/v1/orders/{o['id']}", headers=ws).json()
    assert seen["commission_rate"] == 0.15 and seen["loyalty_rate"] == 0.05 and seen["loyalty"] == round(o["total"] * 0.05, 2)
    after = client.get("/api/v1/admin/stats", headers=admin).json()["loyalty_fund"]
    assert round(after["inflow"] - before["inflow"], 2) == round(o["total"] * 0.05, 2)
    st = client.get("/api/v1/partner/stats", headers=ws).json()
    assert st["net"] == round(st["sales"] - st["commission"] - st["loyalty"] + st["points_payouts_from_terbas"], 2)


def test_shop_orders_earn_no_points(client):
    cust = login(client, "0551237002")
    car = _car(client, cust)
    pr = client.get("/api/v1/products", params={"kind": "tires"}).json()[0]
    o = client.post("/api/v1/orders", headers=cust, json={"product_id": pr["id"], "car_id": car}).json()
    shop = login(client, "0500000010", role="partner")
    for step in ("confirm", "deliver", "cash-received"):
        client.post(f"/api/v1/orders/{o['id']}/{step}", headers=shop)
    assert client.get("/api/v1/me/points", headers=cust).json()["balance"] == 0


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


def test_no_show_suspends_after_three(client):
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
