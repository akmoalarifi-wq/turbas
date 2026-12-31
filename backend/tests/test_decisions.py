"""Decisions of Dec 26 2026: objection window after delivery, what each partner is owed, the tow split,
genuine parts backed by dealer invoices, and the penalty for faking them."""
from datetime import timedelta

from sqlalchemy.orm import Session

from app.db import get_engine
from app.models import Order, Partner, utcnow
from tests.conftest import add_part_photos, back_genuine, login
from tests.test_fleet import _topup, _wallet
from tests.test_flow import _car
from tests.test_review import _priced, _shop, _stock, _ws

V = "/api/v1"


def _admin(c):
    if not hasattr(c, "admin_login"):
        c.admin_login = login(c, "0555555555", role="admin")
    return c.admin_login


def _deliver(c, ws, oid, cash=True):
    c.post(f"{V}/orders/{oid}/confirm", headers=ws)
    add_part_photos(c, ws, oid)
    assert c.post(f"{V}/orders/{oid}/deliver", headers=ws).status_code == 200
    if cash:
        c.post(f"{V}/orders/{oid}/cash-received", headers=ws)


def _age(oid, days):
    """Move an order's delivery back in time, as if the window had passed."""
    with Session(get_engine()) as db:
        o = db.get(Order, oid)
        o.delivered_at -= timedelta(days=days)
        o.objection_until -= timedelta(days=days)
        db.commit()


def _ws_id(c):
    return c.get(f"{V}/partner/me", headers=_ws(c)).json()["id"]


def _statement(c, pid):
    return c.get(f"{V}/admin/partners/{pid}/statement", headers=_admin(c)).json()


# ---------- objection window ----------
def test_window_is_three_days_for_jobs_and_seven_for_parts(client):
    cust = login(client, "0551400001")
    car = _car(client, cust)
    ws = _ws(client)
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 200), "car_id": car}).json()
    _deliver(client, ws, o["id"])
    seen = client.get(f"{V}/orders/{o['id']}", headers=cust).json()
    assert seen["can_object"] and seen["money_held"]
    with Session(get_engine()) as db:
        x = db.get(Order, o["id"])
        assert round((x.objection_until - x.delivered_at).total_seconds() / 86400) == 3
    pid, shop = _shop(client, price=80)
    p = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car}).json()
    for step in ("confirm", "deliver", "cash-received"):
        client.post(f"{V}/orders/{p['id']}/{step}", headers=shop)
    with Session(get_engine()) as db:
        x = db.get(Order, p["id"])
        assert round((x.objection_until - x.delivered_at).total_seconds() / 86400) == 7


def test_objection_once_and_only_inside_the_window(client):
    cust = login(client, "0551400002")
    car = _car(client, cust)
    ws = _ws(client)
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 200), "car_id": car}).json()
    _deliver(client, ws, o["id"])
    assert client.post(f"{V}/orders/{o['id']}/objection", headers=cust, json={"reason": "الصوت رجع"}).status_code == 201
    assert client.post(f"{V}/orders/{o['id']}/objection", headers=cust, json={"reason": "مرة ثانية"}).status_code == 409
    seen = client.get(f"{V}/orders/{o['id']}", headers=ws).json()
    assert seen["objection"]["status"] == "open" and seen["money_held"]
    late = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 150), "car_id": car}).json()
    _deliver(client, ws, late["id"])
    _age(late["id"], 4)
    assert client.post(f"{V}/orders/{late['id']}/objection", headers=cust, json={"reason": "تأخرت"}).status_code == 409


def test_refund_of_a_wallet_order_puts_cash_and_gift_back_and_takes_points(client):
    cust = login(client, "0551400003")
    car = _car(client, cust)
    ws = _ws(client)
    _topup(client, _admin(client), cust, 500, "TRX-D001")  # 500 cash + 15 gift
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 510), "car_id": car, "payment_method": "wallet"}).json()
    assert _wallet(client, cust) == (0, 5)
    _deliver(client, ws, o["id"], cash=False)
    assert client.get(f"{V}/me/points", headers=cust).json()["balance"] > 0
    client.post(f"{V}/orders/{o['id']}/objection", headers=cust, json={"reason": "ما انصلحت"})
    ob = next(x for x in client.get(f"{V}/admin/objections", headers=_admin(client)).json() if x["order_id"] == o["id"])
    r = client.post(f"{V}/admin/objections/{ob['id']}", headers=_admin(client), json={"decision": "refund", "note": "ثبت"}).json()
    assert r["order_status"] == "refunded"
    assert _wallet(client, cust) == (500, 15)
    assert client.get(f"{V}/me/points", headers=cust).json()["balance"] == 0
    st = _statement(client, _ws_id(client))
    line = next(x for x in st["lines"] if x["order_id"] == o["id"])
    assert line["net"] == 0 and not line["held"]


def test_refund_of_a_cash_order_is_paid_back_outside_the_wallet_and_the_workshop_owes_it(client):
    cust = login(client, "0551400004")
    car = _car(client, cust)
    ws = _ws(client)
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 300), "car_id": car}).json()
    _deliver(client, ws, o["id"])
    client.post(f"{V}/orders/{o['id']}/objection", headers=cust, json={"reason": "الشغل خربان"})
    ob = next(x for x in client.get(f"{V}/admin/objections", headers=_admin(client)).json() if x["order_id"] == o["id"])
    client.post(f"{V}/admin/objections/{ob['id']}", headers=_admin(client), json={"decision": "refund"})
    assert _wallet(client, cust) == (0, 0)  # paid in cash, so it goes back in cash or by transfer, not to the wallet
    a = _admin(client)
    row = next(x for x in client.get(f"{V}/admin/refunds", headers=a).json() if x["order_id"] == o["id"])
    assert not row["paid"] and row["amount"] == 300
    assert client.post(f"{V}/admin/refunds/{o['id']}", headers=a, json={"how": "transfer", "ref": "FT123"}).status_code == 200
    assert client.post(f"{V}/admin/refunds/{o['id']}", headers=a, json={"how": "cash"}).status_code == 404
    row = next(x for x in client.get(f"{V}/admin/refunds", headers=a).json() if x["order_id"] == o["id"])
    assert row["paid"] and "تحويل" in row["note"]
    line = next(x for x in _statement(client, _ws_id(client))["lines"] if x["order_id"] == o["id"])
    assert line["net"] == -300  # the workshop kept the customer's cash


def test_release_and_what_the_workshop_is_owed(client):
    cust = login(client, "0551400005")
    car = _car(client, cust)
    ws = _ws(client)
    wid = _ws_id(client)
    _topup(client, _admin(client), cust, 1000, "TRX-D002")
    before = _statement(client, wid)
    # wallet job: Terbas has the money and owes the workshop the rest after 15% + 5%
    w = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 200), "car_id": car, "payment_method": "wallet"}).json()
    _deliver(client, ws, w["id"], cash=False)
    st = _statement(client, wid)
    assert st["held"] - before["held"] == 160 and st["balance"] == before["balance"]
    client.post(f"{V}/orders/{w['id']}/objection", headers=cust, json={"reason": "فيه خلل بسيط"})
    ob = next(x for x in client.get(f"{V}/admin/objections", headers=_admin(client)).json() if x["order_id"] == w["id"])
    _age(w["id"], 4)
    assert _statement(client, wid)["balance"] == before["balance"]  # still held while the objection is open
    client.post(f"{V}/admin/objections/{ob['id']}", headers=_admin(client), json={"decision": "release"})
    assert _statement(client, wid)["balance"] == round(before["balance"] + 160, 2)
    # cash job past its window: the workshop owes Terbas 15% + 5%
    c = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 100), "car_id": car}).json()
    _deliver(client, ws, c["id"])
    _age(c["id"], 4)
    assert _statement(client, wid)["balance"] == round(before["balance"] + 160 - 20, 2)
    # recording a payment to the workshop
    st = client.post(f"{V}/admin/partners/{wid}/settlement", headers=_admin(client),
                     json={"direction": "to_partner", "amount": 140, "note": "تحويل"}).json()
    assert st["balance"] == round(before["balance"], 2)
    assert client.get(f"{V}/partner/payouts", headers=ws).json()["balance"] == st["balance"]


# ---------- tow: 120 from the customer, 100 to the driver, 20 to Terbas, none of it the workshop's ----------
def test_tow_is_not_the_workshops_sale(client):
    cust = login(client, "0551400006")
    car = _car(client, cust)
    ws = _ws(client)
    wid = _ws_id(client)
    assert client.get(f"{V}/home").json()["tow"] == {"fee": 120, "round_fee": 240, "hyd_fee": 200, "hyd_round_fee": 400, "max_km": 25}
    before = _statement(client, wid)["balance"]
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 100), "car_id": car, "tow": True,
                                                        "tow_address": "حي العريجاء الغربي"}).json()
    assert o["total"] == 220
    _deliver(client, ws, o["id"])
    seen = client.get(f"{V}/orders/{o['id']}", headers=ws).json()
    assert seen["commission"] == 15 and seen["loyalty"] == 5  # on the 100 job, not the 220
    _age(o["id"], 4)
    # the workshop took 220 cash: it owes Terbas 15 + 5 and the 120 tow money
    assert _statement(client, wid)["balance"] == round(before - 140, 2)
    stats = client.get(f"{V}/admin/stats", headers=_admin(client)).json()["tows"]
    assert stats["collected"] >= 120 and stats["to_drivers"] >= 100
    assert client.put(f"{V}/admin/rates/tow_driver_share", headers=_admin(client), json={"percent": 130}).status_code == 422


# ---------- genuine parts ----------
def test_genuine_only_with_an_approved_dealer_invoice_and_only_that_many(client):
    cust = login(client, "0551400007")
    car = _car(client, cust)
    pid, shop = _shop(client, price=200, grade="أصلي")
    listed = lambda: next(x for x in client.get(f"{V}/products", params={"kind": "parts"}).json() if x["id"] == pid)  # noqa: E731
    assert listed()["grade"] == "تجاري"  # no invoice yet
    # no terms, no invoice
    r = client.post(f"{V}/partner/genuine/invoices", headers=shop, files={"file": ("i.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 64, "image/png")},
                    data={"product_id": str(pid), "quantity": "1", "supplier_name": "وكيل"})
    assert r.status_code == 409
    o = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car}).json()
    assert client.get(f"{V}/orders/{o['id']}", headers=shop).json()["commission_rate"] == 0.10
    client.post(f"{V}/orders/{o['id']}/cancel", headers=cust, json={})
    back_genuine(client, shop, pid, quantity=1)
    assert listed()["grade"] == "أصلي"
    g = client.get(f"{V}/partner/genuine", headers=shop).json()
    assert g["accepted_at"] and next(x for x in g["products"] if x["id"] == pid)["genuine_left"] == 1
    o1 = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car}).json()
    assert client.get(f"{V}/orders/{o1['id']}", headers=shop).json()["commission_rate"] == 0.06
    assert listed()["grade"] == "تجاري"  # the invoice's quantity is used up
    o2 = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car}).json()
    assert client.get(f"{V}/orders/{o2['id']}", headers=shop).json()["commission_rate"] == 0.10
    # cancelling the genuine order frees its quantity again
    client.post(f"{V}/orders/{o1['id']}/cancel", headers=cust, json={})
    assert listed()["grade"] == "أصلي"


def test_rejected_invoice_backs_nothing(client):
    pid, shop = _shop(client, price=90, grade="أصلي")
    client.post(f"{V}/partner/genuine/terms", headers=shop)
    r = client.post(f"{V}/partner/genuine/invoices", headers=shop, files={"file": ("i.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 64, "image/png")},
                    data={"product_id": str(pid), "quantity": "5", "supplier_name": "موزع مو معتمد"}).json()
    client.post(f"{V}/admin/genuine-invoices/{r['id']}", headers=_admin(client), json={"approve": False, "note": "مو وكيل"})
    g = client.get(f"{V}/partner/genuine", headers=shop).json()
    assert next(x for x in g["products"] if x["id"] == pid)["genuine_left"] == 0


def test_fraud_refunds_the_customer_suspends_the_shop_and_adds_the_penalty(client):
    cust = login(client, "0551400008")
    car = _car(client, cust)
    pid, shop = _shop(client, price=300, grade="أصلي")
    back_genuine(client, shop, pid, quantity=3)
    shop_id = client.get(f"{V}/partner/me", headers=shop).json()["id"]
    o = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car}).json()
    for step in ("confirm", "deliver", "cash-received"):
        client.post(f"{V}/orders/{o['id']}/{step}", headers=shop)
    # never without a reason and evidence
    assert client.post(f"{V}/admin/partners/{shop_id}/fraud", headers=_admin(client), json={"order_id": o["id"], "reason": "x",
                                                                                            "evidence": ""}).status_code == 422
    st = client.post(f"{V}/admin/partners/{shop_id}/fraud", headers=_admin(client), json={
        "order_id": o["id"], "reason": "القطعة تجارية مبيوعة على إنها أصلية", "evidence": "تقرير الوكيل بالفحص"}).json()
    assert st["penalties"] == 10000 and st["held"] == 0 and st["balance"] <= -10000
    assert client.get(f"{V}/orders/{o['id']}", headers=cust).json()["status"] == "refunded"
    assert _wallet(client, cust) == (0, 0)  # paid in cash: it's paid back in cash or by transfer
    assert any(x["order_id"] == o["id"] and not x["paid"] for x in client.get(f"{V}/admin/refunds", headers=_admin(client)).json())
    with Session(get_engine()) as db:
        assert db.get(Partner, shop_id).active is False
    assert _stock(pid) >= 1


def test_tow_one_way_or_round_trip_and_the_driver_message(client):
    cust = login(client, "0551400009")
    car = _car(client, cust)
    one = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 100), "car_id": car, "tow": True,
                                                          "tow_address": "حي العريجاء الغربي"}).json()
    rnd = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 100), "car_id": car, "tow": True,
                                                          "tow_trip": "round", "tow_address": "حي العريجاء الغربي"}).json()
    hyd = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 100), "car_id": car, "tow": True,
                                                          "tow_truck": "hydraulic", "tow_trip": "round",
                                                          "tow_address": "حي العريجاء الغربي"}).json()
    assert (one["tow_fee"], one["tow_trip"]) == (120, "one_way") and (rnd["tow_fee"], rnd["tow_trip"]) == (240, "round")
    assert (hyd["tow_fee"], hyd["tow_truck"]) == (400, "hydraulic")
    with Session(get_engine()) as db:
        assert [db.get(Order, x["id"]).tow_driver_share for x in (one, rnd, hyd)] == [100, 200, 300]
    a = _admin(client)
    assert client.post(f"{V}/admin/tow-drivers", headers=a, json={"name": "أبو فهد", "phone": "0551112222"}).status_code == 201
    assert client.get(f"{V}/admin/tow-drivers", headers=a).json()[-1]["phone"].endswith("551112222")
    seen = client.get(f"{V}/orders/{rnd['id']}", headers=a).json()
    assert seen["customer_phone"] and seen["tow_address"] and seen["tow_trip"] == "round" and "partner_area" in seen
    assert client.put(f"{V}/admin/rates/tow_driver_share_round", headers=a, json={"percent": 250}).status_code == 422
