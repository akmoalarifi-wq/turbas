from tests.conftest import add_part_photos, login
from tests.test_flow import _car


def _setup_company(client, billing="prepaid", **extra):
    admin = login(client, "0555555555", role="admin")
    r = client.post("/api/v1/admin/companies", headers=admin, json={"name": "شركة المقاولات", "manager_phone": "0559990001",
                    "manager_name": "مدير الأسطول", "billing": billing, "approval_limit": 200, **extra})
    assert r.status_code == 201, r.text
    mgr = login(client, "0559990001")
    assert client.post("/api/v1/company/members", headers=mgr, json={"phone": "0559990002", "name": "سواق 1"}).status_code == 201
    driver = login(client, "0559990002")
    return admin, mgr, driver


def _ws_offer(c, code="WR-1001", service=None):
    params = {"service_def_id": service} if service else {}
    return next(o for o in c.get("/api/v1/offers", params=params).json() if o["provider"]["code"] == code)


def test_fleet_wallet_approval_and_dashboard(client):
    admin, mgr, driver = _setup_company(client)
    car = _car(client, mgr)
    # the driver sees the company car
    assert [c["id"] for c in client.get("/api/v1/me/cars", headers=driver).json()] == [car]
    # prepaid with no balance: refused
    off = _ws_offer(client)
    assert client.post("/api/v1/orders", headers=driver, json={"offer_id": off["id"], "car_id": car}).status_code == 402
    # manager asks to top up 10,000; admin confirms; 2% bonus
    assert client.post("/api/v1/me/wallet/topup-request", headers=driver, json={"amount": 10000}).status_code == 403
    r = client.post("/api/v1/me/wallet/topup-request", headers=mgr, json={"amount": 10000, "method": "sadad"}).json()
    assert r["bonus"] == 300  # companies get 3% by transfer or SADAD
    t = next(x for x in client.get("/api/v1/admin/topups", headers=admin).json() if x["status"] == "pending")
    assert t["method"] == "sadad"
    assert client.post(f"/api/v1/admin/topups/{t['id']}", headers=admin, json={"confirm": True, "amount": 9800}).json()["balance"] == 9800 + 294
    client.post(f"/api/v1/admin/companies/{client.get('/api/v1/company', headers=mgr).json()['company']['id']}/payment",
                headers=admin, json={"amount": 106})  # round the sample balance to 10,200
    # small order from the driver goes straight to the workshop, paid from the wallet
    o = client.post("/api/v1/orders", headers=driver, json={"offer_id": off["id"], "car_id": car}).json()
    assert o["approval"] == "" and o["payment_method"] == "company"
    assert client.get("/api/v1/me", headers=mgr).json()["wallet"] == 10200 - o["total"]
    # a tow truck pushes this one over the manager's limit: it waits for approval and the workshop can't see it
    big = client.post("/api/v1/orders", headers=driver, json={"offer_id": off["id"], "car_id": car, "tow": True,
                                                                "tow_address": "مستودع الشركة، حي السلي"}).json()
    assert big["approval"] == "pending" and big["tow_fee"] == 150
    ws = login(client, "0500000001", role="partner")
    assert client.get(f"/api/v1/orders/{big['id']}", headers=ws).status_code == 404
    assert client.post(f"/api/v1/orders/{big['id']}/approval/approve", headers=driver).status_code == 403
    dash = client.get("/api/v1/company", headers=mgr).json()
    assert [x["order_id"] for x in dash["pending_approvals"]] == [big["id"]]
    assert client.post(f"/api/v1/orders/{big['id']}/approval/reject", headers=mgr).json()["status"] == "cancelled"
    assert client.get("/api/v1/me", headers=mgr).json()["wallet"] == 10200 - o["total"]  # refunded
    # the workshop finishes the first one: paid without cash, no personal points, costs show on the dashboard
    client.post(f"/api/v1/orders/{o['id']}/confirm", headers=ws)
    add_part_photos(client, ws, o["id"])
    done = client.post(f"/api/v1/orders/{o['id']}/deliver", headers=ws).json()
    assert done["payment_status"] == "paid"
    assert client.get("/api/v1/me/points", headers=driver).json()["balance"] == 0
    dash = client.get("/api/v1/company", headers=mgr).json()
    assert dash["maintenance"]["total"] == o["total"] and dash["maintenance"]["systems"][0]["name"] == "فرامل"
    assert dash["spend"]["month"] == o["total"]
    # outsiders see nothing
    other = login(client, "0551235555")
    assert client.get("/api/v1/company", headers=other).status_code == 404
    assert client.get(f"/api/v1/orders/{o['id']}", headers=other).status_code == 404


def test_monthly_billing_credit_and_auto_pick(client):
    admin = login(client, "0555555555", role="admin")
    client.post("/api/v1/admin/companies", headers=admin, json={"name": "شركة النقل", "manager_phone": "0559990011",
                "billing": "monthly", "credit_limit": 1000, "approval_limit": 5000})
    mgr = login(client, "0559990011")
    car = _car(client, mgr)
    sid = _ws_offer(client)["service_def_id"]
    o = client.post("/api/v1/orders", headers=mgr, json={"service_def_id": sid, "auto_pick": True, "car_id": car}).json()
    assert o["provider_code"] in ("WR-1001", "WR-1002")
    cid = next(c["id"] for c in client.get("/api/v1/admin/companies", headers=admin).json() if c["name"] == "شركة النقل")
    assert client.get("/api/v1/me", headers=mgr).json()["wallet"] == -o["total"]  # owes it until month end
    assert client.post(f"/api/v1/admin/companies/{cid}/payment", headers=admin, json={"amount": o["total"]}).json()["balance"] == 0
    # beyond the credit limit
    for _ in range(10):
        r = client.post("/api/v1/orders", headers=mgr, json={"service_def_id": sid, "auto_pick": True, "car_id": car})
        if r.status_code != 201:
            break
    assert r.status_code == 402


def test_individual_wallet_and_maintenance(client):
    admin = login(client, "0555555555", role="admin")
    cust = login(client, "0551235001")
    car = _car(client, cust)
    # under 500 a person gets 1%; from 500 up by transfer or SADAD, 3%
    assert client.post("/api/v1/me/wallet/topup-request", headers=cust, json={"amount": 300}).json()["bonus"] == 3
    t = next(x for x in client.get("/api/v1/admin/topups", headers=admin).json() if x["status"] == "pending")
    client.post(f"/api/v1/admin/topups/{t['id']}", headers=admin, json={"confirm": False})
    assert client.post("/api/v1/me/wallet/topup-request", headers=cust, json={"amount": 500}).json()["bonus"] == 15
    t = next(x for x in client.get("/api/v1/admin/topups", headers=admin).json() if x["status"] == "pending")
    client.post(f"/api/v1/admin/topups/{t['id']}", headers=admin, json={"confirm": True})
    w = client.get("/api/v1/me/wallet", headers=cust).json()
    assert w["balance"] == 515 and {e["kind"] for e in w["entries"]} == {"topup", "bonus"}
    assert (w["cash"], w["gift"]) == (500, 15)
    off = _ws_offer(client)
    o = client.post("/api/v1/orders", headers=cust, json={"offer_id": off["id"], "car_id": car, "payment_method": "wallet"}).json()
    ws = login(client, "0500000001", role="partner")
    client.post(f"/api/v1/orders/{o['id']}/confirm", headers=ws)
    add_part_photos(client, ws, o["id"])
    client.post(f"/api/v1/orders/{o['id']}/deliver", headers=ws)
    w = client.get("/api/v1/me/wallet", headers=cust).json()
    assert w["gift"] == 15 and w["cash"] == 500 - o["total"]  # cash is spent first, the gift last
    m = client.get("/api/v1/me/maintenance", headers=cust).json()
    assert m["cars"][0]["total"] == o["total"] and m["timeline"][0]["order_id"] == o["id"]
    assert client.get("/api/v1/me/points", headers=cust).json()["balance"] == int(o["total"])  # individuals earn points
    assert client.post("/api/v1/orders", headers=cust, json={"offer_id": off["id"], "car_id": car,
                                                              "payment_method": "company"}).status_code == 422


def test_withdraw_keeps_cash_and_ends_gift(client):
    admin = login(client, "0555555555", role="admin")
    cust = login(client, "0551235002")
    car = _car(client, cust)
    client.post("/api/v1/me/wallet/topup-request", headers=cust, json={"amount": 1000, "method": "transfer"})
    t = next(x for x in client.get("/api/v1/admin/topups", headers=admin).json() if x["status"] == "pending")
    client.post(f"/api/v1/admin/topups/{t['id']}", headers=admin, json={"confirm": True})
    off = _ws_offer(client)
    o = client.post("/api/v1/orders", headers=cust, json={"offer_id": off["id"], "car_id": car, "payment_method": "wallet"}).json()
    w = client.get("/api/v1/me/wallet", headers=cust).json()
    assert (w["cash"], w["gift"]) == (1000 - o["total"], 30)
    # can't take out the gift
    assert client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": w["cash"] + 1}).status_code == 422
    r = client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 200}).json()
    assert r["gift_lost"] == 30
    assert client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 10}).status_code == 409
    wd = next(x for x in client.get("/api/v1/admin/withdrawals", headers=admin).json() if x["status"] == "pending")
    client.post(f"/api/v1/admin/withdrawals/{wd['id']}", headers=admin, json={"confirm": True})
    w = client.get("/api/v1/me/wallet", headers=cust).json()
    assert (w["cash"], w["gift"]) == (800 - o["total"], 0)
    # a cancelled wallet order puts each part back where it came from
    client.post(f"/api/v1/orders/{o['id']}/cancel", headers=cust, json={"reason": "تغيرت الخطة"})
    w = client.get("/api/v1/me/wallet", headers=cust).json()
    assert (w["cash"], w["gift"]) == (800, 0)
    stats = client.get("/api/v1/admin/stats", headers=admin).json()["wallets"]
    assert stats["bonus_forfeited"] == 30
