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
    assert client.post(f"/api/v1/admin/topups/{t['id']}", headers=admin, json={"confirm": True, "amount": 9800, "bank_ref": "TRX-1001"}).json()["balance"] == 9800 + 294
    client.post(f"/api/v1/admin/companies/{client.get('/api/v1/company', headers=mgr).json()['company']['id']}/payment",
                headers=admin, json={"amount": 106})  # round the sample balance to 10,200
    # small order from the driver goes straight to the workshop, paid from the wallet
    o = client.post("/api/v1/orders", headers=driver, json={"offer_id": off["id"], "car_id": car}).json()
    assert o["approval"] == "" and o["payment_method"] == "company"
    assert client.get("/api/v1/me", headers=mgr).json()["wallet"] == 10200 - o["total"]
    # a tow truck pushes this one over the manager's limit: it waits for approval and the workshop can't see it
    big = client.post("/api/v1/orders", headers=driver, json={"offer_id": off["id"], "car_id": car, "tow": True,
                                                                "tow_address": "مستودع الشركة، حي السلي"}).json()
    assert big["approval"] == "pending" and big["tow_fee"] == 120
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
    client.post(f"/api/v1/admin/topups/{t['id']}", headers=admin, json={"confirm": True, "bank_ref": "TRX-2001"})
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


def _topup(client, admin, who, amount, ref):
    client.post("/api/v1/me/wallet/topup-request", headers=who, json={"amount": amount, "method": "transfer"})
    t = next(x for x in client.get("/api/v1/admin/topups", headers=admin).json() if x["status"] == "pending")
    return client.post(f"/api/v1/admin/topups/{t['id']}", headers=admin, json={"confirm": True, "bank_ref": ref})


def _wallet(client, who):
    w = client.get("/api/v1/me/wallet", headers=who).json()
    return w["cash"], w["gift"]


def _deliver(client, order_id):
    ws = login(client, "0500000001", role="partner")
    client.post(f"/api/v1/orders/{order_id}/confirm", headers=ws)
    add_part_photos(client, ws, order_id)
    assert client.post(f"/api/v1/orders/{order_id}/deliver", headers=ws).status_code == 200


def _withdraws(client, admin):
    return [x for x in client.get("/api/v1/admin/withdrawals", headers=admin).json() if x["status"] == "pending"]


def test_withdraw_takes_only_the_gift_of_the_withdrawn_cash(client):
    """His example: top up 5000 (+150 at 3%), withdraw 2000: 60 goes, 90 stays."""
    admin = login(client, "0555555555", role="admin")
    cust = login(client, "0551235002")
    _topup(client, admin, cust, 5000, "TRX-3001")
    assert _wallet(client, cust) == (5000, 150)
    q = client.get("/api/v1/me/wallet/withdraw-quote", headers=cust, params={"amount": 2000}).json()
    assert (q["gift_lost"], q["gift_left"]) == (60, 90)
    r = client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 2000}).json()
    assert r["gift_lost"] == 60 and r["clawback"] == 0 and r["gift_left"] == 90
    # held at once, so it can't be spent while the admin sends it
    assert _wallet(client, cust) == (3000, 90)
    assert client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 10}).status_code == 409
    wd = _withdraws(client, admin)[0]
    client.post(f"/api/v1/admin/withdrawals/{wd['id']}", headers=admin, json={"confirm": True})
    assert _wallet(client, cust) == (3000, 90)
    # the gift can never be taken out
    assert client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 3001}).status_code == 422
    assert client.get("/api/v1/admin/stats", headers=admin).json()["wallets"]["bonus_forfeited"] == 60


def test_rejected_withdrawal_gives_everything_back(client):
    admin = login(client, "0555555555", role="admin")
    cust = login(client, "0551235003")
    _topup(client, admin, cust, 1000, "TRX-4001")
    client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 400})
    assert _wallet(client, cust) == (600, 18)
    client.post(f"/api/v1/admin/withdrawals/{_withdraws(client, admin)[0]['id']}", headers=admin, json={"confirm": False})
    assert _wallet(client, cust) == (1000, 30)
    # and a later withdrawal is priced as if the rejected one never happened
    r = client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 1000}).json()
    assert r["gift_lost"] == 30


def _priced(client, price):
    """A WR-1001 offer at an exact price, on a service it didn't offer before."""
    ws = login(client, "0500000001", role="partner")
    have = {o["service_def_id"] for o in client.get("/api/v1/partner/offers", headers=ws).json()}
    sd = next(x["id"] for x in client.get("/api/v1/services").json() if x["id"] not in have)
    assert client.post("/api/v1/partner/offers", headers=ws, json={"service_def_id": sd, "price": price}).status_code == 201
    return next(o for o in client.get("/api/v1/partner/offers", headers=ws).json() if o["service_def_id"] == sd)["id"]


def _order(client, who, car, price):
    r = client.post("/api/v1/orders", headers=who, json={"offer_id": _priced(client, price), "car_id": car, "payment_method": "wallet"})
    assert r.status_code == 201, r.text
    return r.json()


def test_cancel_loop_cannot_keep_the_gift(client):
    """Top up 1000 (+30), book a 1000 order with the cash, spend the 30 gift on another order, cancel the first,
    withdraw the 1000. The gift went with cash that was never really spent, so what was used of it comes off."""
    admin = login(client, "0555555555", role="admin")
    cust = login(client, "0551235004")
    car = _car(client, cust)
    _topup(client, admin, cust, 1000, "TRX-5001")
    big = _order(client, cust, car, 1000)
    assert _wallet(client, cust) == (0, 30)
    small = _order(client, cust, car, 30)
    assert _wallet(client, cust) == (0, 0)  # cash first, the gift last
    _deliver(client, small["id"])
    client.post(f"/api/v1/orders/{big['id']}/cancel", headers=cust, json={"reason": "غيرت رايي"})
    assert _wallet(client, cust) == (1000, 0)
    can = client.get("/api/v1/me/wallet", headers=cust).json()["withdrawable"]
    assert 970 <= can < 971  # x + 3% of x fits in 1000
    assert client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 1000}).status_code == 422
    r = client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": can}).json()
    assert round(r["clawback"] + can, 2) <= 1000 and r["clawback"] > 29
    cash, gift = _wallet(client, cust)
    assert cash < 0.02 and gift == 0


def test_spent_cash_keeps_its_gift(client):
    """His example: top up 5000 (+150), spend 2500, withdraw 2500: 75 goes, 75 stays for orders."""
    admin = login(client, "0555555555", role="admin")
    cust = login(client, "0551235009")
    car = _car(client, cust)
    _topup(client, admin, cust, 5000, "TRX-9001")
    o = _order(client, cust, car, 2500)
    _deliver(client, o["id"])
    assert client.get("/api/v1/me/wallet", headers=cust).json()["withdrawable"] == 2500
    r = client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 2500}).json()
    assert r["clawback"] == 0 and r["gift_lost"] == 75 and r["gift_left"] == 75
    assert _wallet(client, cust) == (0, 75)
    # the 75 still pays for orders
    o2 = _order(client, cust, car, 70)
    assert _wallet(client, cust) == (0, 5)


def test_many_top_ups_and_withdrawals_leave_only_the_spent_cashs_gift(client):
    admin = login(client, "0555555555", role="admin")
    cust = login(client, "0551235010")
    car = _car(client, cust)
    _topup(client, admin, cust, 1000, "TRX-9101")  # +30
    o = _order(client, cust, car, 1000)
    _deliver(client, o["id"])
    ref = 9102
    for _ in range(5):  # top up and take it straight back, again and again
        _topup(client, admin, cust, 2000, f"TRX-{ref}")
        ref += 1
        r = client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 2000}).json()
        assert r["gift_lost"] == 60
        client.post(f"/api/v1/admin/withdrawals/{_withdraws(client, admin)[0]['id']}", headers=admin, json={"confirm": True})
    assert _wallet(client, cust) == (0, 30)  # only the gift of the 1000 really spent


def test_top_ups_at_different_rates(client):
    """300 by transfer gets 1%, 1000 gets 3%. Withdrawals take the newest cash first, at its own rate."""
    admin = login(client, "0555555555", role="admin")
    cust = login(client, "0551235011")
    _topup(client, admin, cust, 300, "TRX-9201")  # +3
    _topup(client, admin, cust, 1000, "TRX-9202")  # +30
    assert _wallet(client, cust) == (1300, 33)
    r = client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 1100}).json()
    assert r["gift_lost"] == 31  # 1000 at 3% and 100 at 1%
    assert _wallet(client, cust) == (200, 2)


def test_gift_refund_goes_back_as_gift_and_stays_ended_after_withdrawal(client):
    admin = login(client, "0555555555", role="admin")
    cust = login(client, "0551235005")
    car = _car(client, cust)
    _topup(client, admin, cust, 500, "TRX-6001")  # 500 cash + 15 gift
    x = _order(client, cust, car, 510)  # 500 cash + 10 gift
    assert _wallet(client, cust) == (0, 5)
    client.post(f"/api/v1/orders/{x['id']}/cancel", headers=cust, json={"reason": "تأجل"})
    assert _wallet(client, cust) == (500, 15)  # gift back as gift, never as cash
    x = _order(client, cust, car, 510)
    _topup(client, admin, cust, 500, "TRX-6002")  # +500 cash, +15 gift
    assert _wallet(client, cust) == (500, 20)
    r = client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 500}).json()
    assert r["clawback"] == 0 and r["gift_lost"] == 15  # the newest 500, at 3%
    assert _wallet(client, cust) == (0, 5)
    client.post(f"/api/v1/admin/withdrawals/{_withdraws(client, admin)[0]['id']}", headers=admin, json={"confirm": True})
    # the order is cancelled after the withdrawal: its cash comes back and so does its gift, since that
    # top-up's cash is now back in the wallet unspent
    client.post(f"/api/v1/orders/{x['id']}/cancel", headers=cust, json={"reason": "تأجل"})
    assert _wallet(client, cust) == (500, 15)
    # withdrawing that 500 too ends the rest
    r = client.post("/api/v1/me/wallet/withdraw-request", headers=cust, json={"amount": 500}).json()
    assert r["gift_lost"] == 15 and _wallet(client, cust) == (0, 0)


def test_topup_needs_a_bank_reference_and_one_transfer_confirms_once(client):
    admin = login(client, "0555555555", role="admin")
    a = login(client, "0551235006")
    b = login(client, "0551235007")
    client.post("/api/v1/me/wallet/topup-request", headers=a, json={"amount": 1000})
    t = next(x for x in client.get("/api/v1/admin/topups", headers=admin).json() if x["status"] == "pending")
    assert client.post(f"/api/v1/admin/topups/{t['id']}", headers=admin, json={"confirm": True}).status_code == 422
    assert client.post(f"/api/v1/admin/topups/{t['id']}", headers=admin, json={"confirm": True, "bank_ref": "TRX-7001"}).status_code == 200
    assert client.post(f"/api/v1/admin/topups/{t['id']}", headers=admin, json={"confirm": True, "bank_ref": "TRX-7002"}).status_code == 404
    client.post("/api/v1/me/wallet/topup-request", headers=b, json={"amount": 1000})
    t2 = next(x for x in client.get("/api/v1/admin/topups", headers=admin).json() if x["status"] == "pending")
    assert client.post(f"/api/v1/admin/topups/{t2['id']}", headers=admin, json={"confirm": True, "bank_ref": "TRX-7001"}).status_code == 409


def test_no_show_and_admin_cancel_refund_the_wallet(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "no_show_wait_hours", 0)
    admin = login(client, "0555555555", role="admin")
    cust = login(client, "0551235008")
    car = _car(client, cust)
    _topup(client, admin, cust, 1000, "TRX-8001")
    off = _ws_offer(client)
    ws = login(client, "0500000001", role="partner")
    o = client.post("/api/v1/orders", headers=cust, json={"offer_id": off["id"], "car_id": car, "payment_method": "wallet"}).json()
    client.post(f"/api/v1/orders/{o['id']}/confirm", headers=ws)
    assert client.post(f"/api/v1/orders/{o['id']}/no-show", headers=ws).status_code == 200
    assert _wallet(client, cust) == (1000, 30)
    o = client.post("/api/v1/orders", headers=cust, json={"offer_id": off["id"], "car_id": car, "payment_method": "wallet"}).json()
    client.post(f"/api/v1/orders/{o['id']}/confirm", headers=ws)
    client.post(f"/api/v1/orders/{o['id']}/cancel-request", headers=ws, json={"reason": "القطعة ما توفرت"})
    r = next(x for x in client.get("/api/v1/admin/cancel-requests", headers=admin).json() if x["status"] == "pending")
    client.post(f"/api/v1/admin/cancel-requests/{r['id']}", headers=admin, json={"approve": True})
    assert _wallet(client, cust) == (1000, 30)
