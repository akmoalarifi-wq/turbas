"""Full review, Dec 25 2026: one test per hole or bug that was found, so none of them comes back."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_engine
from app.models import Order, OtpChallenge, PointsEntry, Product, PushToken, User, WalletEntry, utcnow
from tests.conftest import back_genuine, TEST_DB, add_part_photos, last_code, login
from tests.test_fleet import _setup_company, _topup, _wallet, _withdraws
from tests.test_flow import _car

V = "/api/v1"
pg_only = pytest.mark.skipif(TEST_DB.startswith("sqlite"), reason="needs a real database to run requests side by side")


def _race(fn, n=8):
    """Send the same request n times at the same moment."""
    gate = Barrier(n)

    def go(_):
        gate.wait()
        return fn()
    with ThreadPoolExecutor(n) as ex:
        return list(ex.map(go, range(n)))


def _ws(c):
    """WR-1001's login, reused within a test (codes are limited per phone)."""
    if not hasattr(c, "ws_login"):
        c.ws_login = login(c, "0500000001", role="partner")
    return c.ws_login


def _priced(c, price):
    """A WR-1001 offer at an exact price, on a service it didn't offer before."""
    ws = _ws(c)
    have = {o["service_def_id"] for o in c.get(f"{V}/partner/offers", headers=ws).json()}
    sd = next(x["id"] for x in c.get(f"{V}/services").json() if x["id"] not in have)
    return c.post(f"{V}/partner/offers", headers=ws, json={"service_def_id": sd, "price": price}).json()["id"]


def _order(c, who, car, price):
    r = c.post(f"{V}/orders", headers=who, json={"offer_id": _priced(c, price), "car_id": car, "payment_method": "wallet"})
    assert r.status_code == 201, r.text
    return r.json()


def _admin(c):
    return login(c, "0555555555", role="admin")


def _uid(c, h):
    return c.get(f"{V}/me", headers=h).json()["id"]


def _give_points(uid, points, days_ago=0):
    with Session(get_engine()) as db:
        db.add(PointsEntry(user_id=uid, points=points, kind="earn", reason="t", created_at=utcnow() - timedelta(days=days_ago)))
        db.commit()


def _shop(c, **kw):
    """A new product at the parts shop, and the shop's login."""
    shop = login(c, "0500000006", role="partner")
    body = {"kind": "parts", "name": "قطعة", "price": 100, "stock": 5, **kw}
    pid = c.post(f"{V}/partner/products", headers=shop, json=body).json()["id"]
    return pid, shop


def _stock(pid):
    with Session(get_engine()) as db:
        return db.get(Product, pid).stock


# ---------- two requests at the same moment ----------
@pg_only
def test_cancel_twice_at_once_refunds_once(client):
    admin, cust = _admin(client), login(client, "0551300001")
    car = _car(client, cust)
    _topup(client, admin, cust, 1000, "RACE-1")
    for _ in range(3):
        o = _order(client, cust, car, 1000)
        _race(lambda: client.post(f"{V}/orders/{o['id']}/cancel", headers=cust, json={}).status_code)
        assert _wallet(client, cust) == (1000, 30)


@pg_only
def test_cancel_while_delivering_is_one_or_the_other(client):
    admin, cust, ws = _admin(client), login(client, "0551300002"), _ws(client)
    car = _car(client, cust)
    _topup(client, admin, cust, 5000, "RACE-2")
    offer = _priced(client, 100)
    for _ in range(6):
        o = client.post(f"{V}/orders", headers=cust, json={"offer_id": offer, "car_id": car, "payment_method": "wallet"}).json()
        client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
        add_part_photos(client, ws, o["id"])
        gate = Barrier(2)

        def hit(which):
            gate.wait()
            if which == "cancel":
                return client.post(f"{V}/orders/{o['id']}/cancel", headers=cust, json={}).status_code
            return client.post(f"{V}/orders/{o['id']}/deliver", headers=ws).status_code
        with ThreadPoolExecutor(2) as ex:
            codes = sorted(ex.map(hit, ["cancel", "deliver"]))
        assert codes == [200, 409]
        with Session(get_engine()) as db:
            row = db.get(Order, o["id"])
            refunded = db.scalar(select(WalletEntry.id).where(WalletEntry.order_id == o["id"], WalletEntry.kind == "refund"))
            assert (row.status == "cancelled") == bool(refunded)


@pg_only
def test_points_cannot_be_spent_twice_at_once(client):
    cust = login(client, "0551300003")
    car = _car(client, cust)
    sid = next(s["id"] for s in client.get(f"{V}/services", params={"q": "فحمات أمامية"}).json())
    off = next(o for o in client.get(f"{V}/offers", params={"service_def_id": sid}).json() if o["provider"]["code"] == "WR-1001")
    _give_points(_uid(client, cust), 1500)  # exactly one 150 SAR job
    codes = _race(lambda: client.post(f"{V}/orders", headers=cust, json={"offer_id": off["id"], "car_id": car, "use_points": True}).status_code)
    assert codes.count(201) == 1
    assert client.get(f"{V}/me/points", headers=cust).json()["balance"] == 0


@pg_only
def test_cancel_twice_at_once_returns_points_and_stock_once(client):
    cust = login(client, "0551300007")
    car = _car(client, cust)
    _give_points(_uid(client, cust), 1500)
    sid = next(s["id"] for s in client.get(f"{V}/services", params={"q": "فحمات أمامية"}).json())
    off = next(o for o in client.get(f"{V}/offers", params={"service_def_id": sid}).json() if o["provider"]["code"] == "WR-1001")
    pid, _ = _shop(client)
    for _ in range(3):
        a = client.post(f"{V}/orders", headers=cust, json={"offer_id": off["id"], "car_id": car, "use_points": True}).json()
        b = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car}).json()
        for o in (a, b):
            _race(lambda: client.post(f"{V}/orders/{o['id']}/cancel", headers=cust, json={}).status_code)
        assert client.get(f"{V}/me/points", headers=cust).json()["balance"] == 1500 and _stock(pid) == 5


@pg_only
def test_last_piece_sold_once(client):
    pid, _ = _shop(client, stock=1)
    people = [login(client, f"055130010{i}") for i in range(6)]
    jobs = [(h, _car(client, h)) for h in people]
    gate = Barrier(len(jobs))

    def buy(job):
        gate.wait()
        return client.post(f"{V}/orders", headers=job[0], json={"product_id": pid, "car_id": job[1]}).status_code
    with ThreadPoolExecutor(len(jobs)) as ex:
        codes = list(ex.map(buy, jobs))
    assert codes.count(201) == 1 and _stock(pid) == 0


@pg_only
def test_addon_accepted_twice_at_once_is_charged_once(client):
    admin, cust, ws = _admin(client), login(client, "0551300005"), _ws(client)
    car = _car(client, cust)
    _topup(client, admin, cust, 1000, "RACE-5")
    o = _order(client, cust, car, 100)
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    a = client.post(f"{V}/orders/{o['id']}/addons", headers=ws, json={"kind": "parts", "title": "قطعة", "price": 50}).json()["addons"][0]["id"]
    _race(lambda: client.post(f"{V}/orders/{o['id']}/addons/{a}/accept", headers=cust).status_code)
    assert _wallet(client, cust)[0] == 850


@pg_only
def test_code_guesses_sent_together_still_count(client):
    client.post(f"{V}/auth/otp/request", json={"phone": "0551300006"})
    bad = "000000" if last_code() != "000000" else "111111"
    codes = []
    for _ in range(4):
        codes += _race(lambda: client.post(f"{V}/auth/otp/verify", json={"phone": "0551300006", "code": bad}).status_code, 10)
    assert codes.count(400) <= 5


# ---------- wallets, companies ----------
def test_personal_order_never_charges_the_company(client):
    """Someone with an open personal order joins a company: extras on that order come from their own wallet, and
    cancelling it can't move the company's money into their pocket."""
    admin, mgr, driver = _setup_company(client)
    _topup(client, admin, mgr, 10000, "CO-1001")
    me = login(client, "0551300010")
    car = _car(client, me)
    _topup(client, admin, me, 100, "CO-1002")
    o = _order(client, me, car, 50)
    ws = _ws(client)
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    client.post(f"{V}/company/members", headers=mgr, json={"phone": "0551300010"})
    client.post(f"{V}/me/company-invite/accept", headers=me)
    assert client.get(f"{V}/me", headers=me).json()["company"]
    before = client.get(f"{V}/company", headers=mgr).json()["wallet"]
    a = client.post(f"{V}/orders/{o['id']}/addons", headers=ws, json={"kind": "labor", "title": "شغل زيادة", "price": 5000}).json()["addons"][0]["id"]
    r = client.post(f"{V}/orders/{o['id']}/addons/{a}/accept", headers=me)
    assert r.status_code == 402  # their own wallet doesn't cover it
    client.post(f"{V}/orders/{o['id']}/cancel", headers=me, json={})
    assert client.get(f"{V}/company", headers=mgr).json()["wallet"] == before


def test_joining_a_company_needs_the_persons_yes(client):
    admin, mgr, driver = _setup_company(client)
    me = login(client, "0551300011", name="خالد")
    _topup(client, admin, me, 500, "INV-1")
    client.post(f"{V}/company/members", headers=mgr, json={"phone": "0551300011"})
    seen = client.get(f"{V}/me", headers=me).json()
    assert seen["company"] is None and seen["wallet"] == 515  # still their own account
    assert seen["company_invite"]["company"] == "شركة المقاولات"
    assert "خالد" not in client.get(f"{V}/company", headers=mgr).text  # the manager doesn't learn whose number it is
    assert client.post(f"{V}/me/company-invite/reject", headers=me).status_code == 200
    assert client.get(f"{V}/me", headers=me).json()["company_invite"] is None
    assert client.post(f"{V}/me/company-invite/accept", headers=me).status_code == 404
    client.post(f"{V}/company/members", headers=mgr, json={"phone": "0551300011"})
    assert client.post(f"{V}/me/company-invite/accept", headers=me).status_code == 200
    assert client.get(f"{V}/me", headers=me).json()["company"]["role"] == "member"
    assert client.post(f"{V}/me/company/leave", headers=me).status_code == 200
    assert client.get(f"{V}/me", headers=me).json()["wallet"] == 515
    # the only manager can't leave the company without one
    assert client.post(f"{V}/me/company/leave", headers=mgr).status_code == 409
    assert client.post(f"{V}/company/members", headers=mgr, json={"phone": "0559990001", "role": "member"}).status_code == 409


def test_company_money_is_for_company_cars(client):
    admin, mgr, driver = _setup_company(client, billing="monthly", credit_limit=5000)
    me = login(client, "0551300012")
    own = _car(client, me)
    client.post(f"{V}/company/members", headers=mgr, json={"phone": "0551300012"})
    client.post(f"{V}/me/company-invite/accept", headers=me)
    offer = _priced(client, 100)
    assert client.post(f"{V}/orders", headers=me, json={"offer_id": offer, "car_id": own}).status_code == 422
    assert client.post(f"{V}/orders", headers=me, json={"offer_id": offer, "car_id": _car(client, mgr)}).status_code == 201


def test_former_driver_loses_the_companys_orders(client):
    admin, mgr, driver = _setup_company(client, billing="monthly", credit_limit=5000)
    car = _car(client, mgr)
    o = client.post(f"{V}/orders", headers=driver, json={"offer_id": _priced(client, 100), "car_id": car}).json()
    uid = _uid(client, driver)
    assert client.delete(f"{V}/company/members/{uid}", headers=mgr).status_code == 200
    assert client.get(f"{V}/orders/{o['id']}", headers=driver).status_code == 404
    assert client.get(f"{V}/orders", headers=driver).json() == []
    assert client.post(f"{V}/orders/{o['id']}/cancel", headers=driver, json={}).status_code == 404


def test_driver_cannot_cancel_a_colleagues_order(client):
    admin, mgr, driver = _setup_company(client, billing="monthly", credit_limit=5000)
    car = _car(client, mgr)
    o = client.post(f"{V}/orders", headers=mgr, json={"offer_id": _priced(client, 100), "car_id": car}).json()
    assert client.post(f"{V}/orders/{o['id']}/cancel", headers=driver, json={}).status_code == 403
    mine = client.post(f"{V}/orders", headers=driver, json={"offer_id": _priced(client, 100), "car_id": car}).json()
    assert client.post(f"{V}/orders/{mine['id']}/cancel", headers=mgr, json={}).status_code == 200  # the manager can


def test_driver_of_a_company_with_cars_has_a_car(client):
    admin, mgr, driver = _setup_company(client)
    _car(client, mgr)
    assert client.get(f"{V}/me", headers=driver).json()["has_car"] is True


def test_extras_count_toward_the_companys_budget(client):
    admin, mgr, driver = _setup_company(client, billing="monthly", credit_limit=50000)
    client.patch(f"{V}/company", headers=mgr, json={"monthly_budget": 150, "approval_limit": 1000})
    car, ws = _car(client, mgr), _ws(client)
    o = client.post(f"{V}/orders", headers=driver, json={"offer_id": _priced(client, 100), "car_id": car}).json()
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    a = client.post(f"{V}/orders/{o['id']}/addons", headers=ws, json={"kind": "labor", "title": "شغل", "price": 100}).json()["addons"][0]["id"]
    assert client.post(f"{V}/orders/{o['id']}/addons/{a}/accept", headers=driver).status_code == 403
    assert client.post(f"{V}/orders/{o['id']}/addons/{a}/accept", headers=mgr).status_code == 200


def test_rejected_company_order_returns_stock_and_points(client):
    admin, mgr, driver = _setup_company(client, billing="monthly", credit_limit=50000)
    car = _car(client, mgr)
    pid, _ = _shop(client, price=300)
    o = client.post(f"{V}/orders", headers=driver, json={"product_id": pid, "car_id": car, "quantity": 2}).json()
    assert o["approval"] == "pending" and _stock(pid) == 3
    client.post(f"{V}/orders/{o['id']}/approval/reject", headers=mgr)
    assert _stock(pid) == 5
    # one that its driver already cancelled is no longer waiting for anyone
    o = client.post(f"{V}/orders", headers=driver, json={"product_id": pid, "car_id": car, "quantity": 2}).json()
    client.post(f"{V}/orders/{o['id']}/cancel", headers=driver, json={})
    assert client.get(f"{V}/company", headers=mgr).json()["pending_approvals"] == []
    assert client.post(f"{V}/orders/{o['id']}/approval/reject", headers=mgr).status_code == 409
    assert _stock(pid) == 5


def test_company_spending_does_not_raise_a_drivers_tier(client):
    admin, mgr, driver = _setup_company(client, billing="monthly", credit_limit=50000, )
    client.patch(f"{V}/company", headers=mgr, json={"approval_limit": 100000})
    car, ws = _car(client, mgr), _ws(client)
    o = client.post(f"{V}/orders", headers=driver, json={"offer_id": _priced(client, 12000), "car_id": car}).json()
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    add_part_photos(client, ws, o["id"])
    assert client.post(f"{V}/orders/{o['id']}/deliver", headers=ws).status_code == 200
    assert client.get(f"{V}/me/points", headers=driver).json()["tier"] == "normal"


def test_wallet_order_cannot_be_paid_again_by_card(client):
    admin, cust = _admin(client), login(client, "0551300020")
    car = _car(client, cust)
    _topup(client, admin, cust, 500, "PAY-1")
    o = _order(client, cust, car, 100)
    assert client.post(f"{V}/orders/{o['id']}/pay", headers=cust).status_code == 409


def test_card_payment_landing_on_a_cancelled_order_is_owed_back(client):
    from tests.test_payments import _webhook
    cust = login(client, "0551300021")
    car = _car(client, cust)
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 100), "car_id": car, "payment_method": "mada"}).json()
    client.post(f"{V}/orders/{o['id']}/pay", headers=cust)
    client.post(f"{V}/orders/{o['id']}/cancel", headers=cust, json={})
    _webhook(client, {"order_id": o["id"], "reference": f"fake_{o['id']}", "status": "paid", "amount": 100})
    assert client.get(f"{V}/orders/{o['id']}", headers=cust).json()["payment_status"] == "refund_pending"


def test_same_bank_transfer_typed_differently_confirms_once(client):
    admin = _admin(client)
    a, b = login(client, "0551300022"), login(client, "0551300023")
    assert _topup(client, admin, a, 1000, "FT 2612 99").status_code == 200
    assert _topup(client, admin, b, 1000, " ft261299 ").status_code == 409
    assert _topup(client, admin, b, 1000, "FT٢٦١٢٩٩").status_code in (404, 409)


def test_withdrawing_less_than_a_halala_is_refused(client):
    admin, cust = _admin(client), login(client, "0551300024")
    _topup(client, admin, cust, 1000, "TINY-1")
    assert client.post(f"{V}/me/wallet/withdraw-request", headers=cust, json={"amount": 0.001}).status_code == 422
    assert _wallet(client, cust) == (1000, 30)


def test_gift_refunded_during_a_withdrawal_comes_back_if_its_rejected(client):
    admin, cust = _admin(client), login(client, "0551300025")
    car = _car(client, cust)
    _topup(client, admin, cust, 500, "GF-1001")
    x = _order(client, cust, car, 510)  # 500 cash + 10 gift
    _topup(client, admin, cust, 500, "GF-1002")
    client.post(f"{V}/me/wallet/withdraw-request", headers=cust, json={"amount": 500})
    client.post(f"{V}/orders/{x['id']}/cancel", headers=cust, json={})
    client.post(f"{V}/admin/withdrawals/{_withdraws(client, admin)[0]['id']}", headers=admin, json={"confirm": False})
    assert _wallet(client, cust) == (1000, 30)


def test_wallet_never_pays_out_more_than_it_should(client):
    """Random top-ups, orders, cancellations and withdrawals: nobody ever gets out more than they put in plus the gift
    their real spending earned."""
    import random
    rng = random.Random(7)
    admin, ws = _admin(client), _ws(client)
    for person in range(4):
        cust = login(client, f"055130003{person}")
        car = _car(client, cust)
        put, granted, out, live, prices = 0, 0.0, 0.0, {}, {}
        for step in range(22):
            act = rng.choice(["top", "order", "order", "cancel", "cancel", "deliver", "out", "decide"])
            if act == "top" and put < 4000:
                amt = rng.choice([300, 500, 1000])
                assert _topup(client, admin, cust, amt, f"RND-{person}-{step}").status_code == 200
                put += amt
                granted += amt * (0.03 if amt >= 500 else 0.01)
            elif act == "order":
                price = rng.choice([10, 30, 250, 777, 1000])
                if price not in prices:
                    prices[price] = _priced(client, price)
                r = client.post(f"{V}/orders", headers=cust, json={"offer_id": prices[price], "car_id": car, "payment_method": "wallet"})
                if r.status_code == 201:
                    live[r.json()["id"]] = price
            elif act == "cancel" and live:
                oid = rng.choice(list(live))
                if client.post(f"{V}/orders/{oid}/cancel", headers=cust, json={}).status_code == 200:
                    live.pop(oid)
            elif act == "deliver" and live:
                oid = rng.choice(list(live))
                client.post(f"{V}/orders/{oid}/confirm", headers=ws)
                client.post(f"{V}/orders/{oid}/start", headers=ws)
            elif act == "out":
                can = client.get(f"{V}/me/wallet", headers=cust).json()["withdrawable"]
                if can > 0:
                    amt = round(can * rng.choice([0.3, 1]), 2)
                    if amt > 0 and client.post(f"{V}/me/wallet/withdraw-request", headers=cust, json={"amount": amt}).status_code == 201:
                        out += amt
            elif act == "decide":
                for w in _withdraws(client, admin):
                    ok = rng.random() < 0.6
                    client.post(f"{V}/admin/withdrawals/{w['id']}", headers=admin, json={"confirm": ok})
                    if not ok:
                        out -= w["amount"]
            cash, gift = _wallet(client, cust)
            assert cash >= 0 and gift >= 0
            w = client.get(f"{V}/me/wallet", headers=cust).json()
            spent = sum(live.values())
            assert out + spent + w["withdrawable"] <= put + granted * min(1, spent / put if put else 0) + 0.05


# ---------- points ----------
def test_booking_and_cancelling_does_not_renew_old_points(client):
    cust = login(client, "0551300040")
    car, uid = _car(client, cust), _uid(client, cust)
    _give_points(uid, 1500, days_ago=725)
    sid = next(s["id"] for s in client.get(f"{V}/services", params={"q": "فحمات أمامية"}).json())
    off = next(o for o in client.get(f"{V}/offers", params={"service_def_id": sid}).json() if o["provider"]["code"] == "WR-1001")
    before = client.get(f"{V}/me/points", headers=cust).json()["next_expiry"]
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": off["id"], "car_id": car, "use_points": True}).json()
    client.post(f"{V}/orders/{o['id']}/cancel", headers=cust, json={})
    after = client.get(f"{V}/me/points", headers=cust).json()
    assert after["balance"] == 1500 and after["next_expiry"] == before


def test_refunded_payment_takes_its_points_back(client):
    from tests.test_payments import _webhook
    cust, ws = login(client, "0551300041"), _ws(client)
    car = _car(client, cust)
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 100), "car_id": car, "payment_method": "mada"}).json()
    client.post(f"{V}/orders/{o['id']}/pay", headers=cust)
    ev = {"order_id": o["id"], "reference": f"fake_{o['id']}", "status": "paid", "amount": 100}
    _webhook(client, ev)
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    add_part_photos(client, ws, o["id"])
    client.post(f"{V}/orders/{o['id']}/deliver", headers=ws)
    assert client.get(f"{V}/me/points", headers=cust).json()["balance"] == 100
    _webhook(client, {**ev, "status": "refunded"})
    assert client.get(f"{V}/me/points", headers=cust).json()["balance"] == 0


def test_free_order_paid_with_points_closes_by_itself(client):
    cust, ws = login(client, "0551300042"), _ws(client)
    car = _car(client, cust)
    _give_points(_uid(client, cust), 1500)
    sid = next(s["id"] for s in client.get(f"{V}/services", params={"q": "فحمات أمامية"}).json())
    off = next(o for o in client.get(f"{V}/offers", params={"service_def_id": sid}).json() if o["provider"]["code"] == "WR-1001")
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": off["id"], "car_id": car, "use_points": True}).json()
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    add_part_photos(client, ws, o["id"])
    client.post(f"{V}/orders/{o['id']}/deliver", headers=ws)
    assert client.get(f"{V}/orders/{o['id']}", headers=cust).json()["can_review"] is True  # nothing to pay, so nothing to wait for


def test_cancelled_redemptions_are_not_counted_as_paid(client):
    cust, admin = login(client, "0551300043"), _admin(client)
    car = _car(client, cust)
    _give_points(_uid(client, cust), 1500)
    sid = next(s["id"] for s in client.get(f"{V}/services", params={"q": "فحمات أمامية"}).json())
    off = next(o for o in client.get(f"{V}/offers", params={"service_def_id": sid}).json() if o["provider"]["code"] == "WR-1001")
    before = client.get(f"{V}/admin/stats", headers=admin).json()["points_payouts"]
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": off["id"], "car_id": car, "use_points": True}).json()
    client.post(f"{V}/orders/{o['id']}/cancel", headers=cust, json={})
    assert client.get(f"{V}/admin/stats", headers=admin).json()["points_payouts"] == before


# ---------- commissions, prices, stock ----------
def test_commission_follows_the_product_not_the_shop(client):
    """A tire shop listing commercial parts still pays the commercial rate."""
    cust = login(client, "0551300050")
    car = _car(client, cust)
    tires = login(client, "0500000010", role="partner")
    for kind, grade, rate in (("parts", "تجاري", 0.10), ("parts", "اصلي ", 0.06), ("tires", "تجاري", 0.06)):
        pid = client.post(f"{V}/partner/products", headers=tires, json={"kind": kind, "name": "منتج", "grade": grade, "price": 100, "stock": 3}).json()["id"]
        if kind == "parts" and rate == 0.06:
            back_genuine(client, tires, pid)
        o = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car}).json()
        assert client.get(f"{V}/orders/{o['id']}", headers=tires).json()["commission_rate"] == rate


def test_price_changed_after_the_customer_saw_it(client):
    cust = login(client, "0551300051")
    car = _car(client, cust)
    pid, shop = _shop(client, price=100)
    client.patch(f"{V}/partner/products/bulk", headers=shop, json={"rows": [{"id": pid, "price": 900}]})
    r = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car, "expected_total": 100})
    assert r.status_code == 409 and "900" in r.json()["detail"] and _stock(pid) == 5
    assert client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car, "expected_total": 900}).status_code == 201


def test_editing_a_product_keeps_which_car_it_fits(client):
    brand = client.get(f"{V}/vehicles/brands").json()[0]["id"]
    pid, shop = _shop(client, fits_brand_id=brand)
    client.put(f"{V}/partner/products/{pid}", headers=shop, json={"kind": "parts", "name": "قطعة", "price": 120, "stock": 5})
    got = client.get(f"{V}/partner/products/{pid}", headers=shop).json()
    assert got["price"] == 120 and got["fits_brand_id"] == brand


def test_tow_shows_on_the_invoice(client):
    cust, ws = login(client, "0551300052"), _ws(client)
    car = _car(client, cust)
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 100), "car_id": car, "tow": True,
                                                        "tow_address": "حي العريجاء الغربي"}).json()
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    add_part_photos(client, ws, o["id"])
    for step in ("deliver", "cash-received"):
        client.post(f"{V}/orders/{o['id']}/{step}", headers=ws)
    inv = client.get(f"{V}/orders/{o['id']}/invoice", headers=cust).json()
    assert inv["total"] == 220 and round(sum(x["amount"] for x in inv["lines"]), 2) == 220


# ---------- no-shows, cancellations, photos ----------
def test_workshop_cannot_call_a_no_show_minutes_after_accepting(client):
    cust, ws = login(client, "0551300060"), _ws(client)
    car = _car(client, cust)
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 100), "car_id": car}).json()
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    assert client.post(f"{V}/orders/{o['id']}/no-show", headers=ws).status_code == 409
    with Session(get_engine()) as db:
        db.get(Order, o["id"]).confirmed_at = utcnow() - timedelta(hours=25)
        db.commit()
    assert client.post(f"{V}/orders/{o['id']}/no-show", headers=ws).status_code == 200


def test_no_show_returns_stock_and_skips_deliveries(client):
    cust = login(client, "0551300061")
    car = _car(client, cust)
    pid, shop = _shop(client)
    ids = []
    for extra in ({}, {"delivery_option": "to_customer", "delivery_address": "حي العريجاء الغربي"}):
        o = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car, **extra}).json()
        client.post(f"{V}/orders/{o['id']}/confirm", headers=shop)
        ids.append(o["id"])
    with Session(get_engine()) as db:
        for i in ids:
            db.get(Order, i).confirmed_at = utcnow() - timedelta(hours=30)
        db.commit()
    assert _stock(pid) == 3
    assert client.post(f"{V}/orders/{ids[0]}/no-show", headers=shop).status_code == 200
    assert _stock(pid) == 4
    assert client.post(f"{V}/orders/{ids[1]}/no-show", headers=shop).status_code == 409  # the shop goes to the customer


def test_appointment_time_with_a_zone_is_kept_right(client):
    from datetime import timezone
    cust, ws = login(client, "0551300062"), _ws(client)
    car = _car(client, cust)
    at = (utcnow() + timedelta(hours=1)).replace(tzinfo=timezone.utc).astimezone(timezone(timedelta(hours=3)))
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 100), "car_id": car, "appointment_at": at.isoformat()}).json()
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    with Session(get_engine()) as db:
        row = db.get(Order, o["id"])
        assert abs(row.appointment_at - (utcnow() + timedelta(hours=1))) < timedelta(minutes=5)


def test_finished_job_cannot_be_cancelled_or_lose_its_photos(client):
    cust, ws, admin = login(client, "0551300063"), _ws(client), _admin(client)
    car = _car(client, cust)
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": next(
        x["id"] for x in client.get(f"{V}/offers").json() if x["service_name"] == "تغيير فحمات أمامية" and x["provider"]["code"] == "WR-1001"),
        "car_id": car}).json()
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    client.post(f"{V}/orders/{o['id']}/cancel-request", headers=ws, json={"reason": "ما توفرت القطعة"})
    add_part_photos(client, ws, o["id"])
    before = client.get(f"{V}/orders/{o['id']}", headers=cust).json()["photos"]
    client.post(f"{V}/orders/{o['id']}/deliver", headers=ws)
    from tests.conftest import PNG
    r = client.post(f"{V}/orders/{o['id']}/photos/old_before", headers=ws, files={"file": ("p.png", PNG, "image/png")})
    assert r.status_code == 409 and client.get(f"{V}/orders/{o['id']}", headers=cust).json()["photos"] == before
    rid = client.get(f"{V}/admin/cancel-requests", headers=admin).json()[0]["id"]
    assert client.post(f"{V}/admin/cancel-requests/{rid}", headers=admin, json={"approve": True}).status_code == 409


# ---------- sign-in ----------
def test_code_typed_with_arabic_digits(client):
    client.post(f"{V}/auth/otp/request", json={"phone": "0551300070"})
    code = last_code().translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    assert client.post(f"{V}/auth/otp/verify", json={"phone": "0551300070", "code": code}).status_code == 200


def test_sign_in_does_not_reveal_who_is_a_partner_or_admin(client):
    for role, real, fake in (("partner", "0500000001", "0551300071"), ("admin", "0555555555", "0551300072")):
        seen = []
        for phone in (real, fake):
            client.post(f"{V}/auth/otp/request", json={"phone": phone, "role": role})
            tries = [client.post(f"{V}/auth/otp/verify", json={"phone": phone, "role": role, "code": "000000"}) for _ in range(6)]
            seen.append([(r.status_code, r.json()["detail"]) for r in tries])
        assert seen[0] == seen[1]


def test_review_code_cannot_be_guessed_forever(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "review_phone", "0500009999")
    monkeypatch.setattr(get_settings(), "review_code", "246810")
    codes = [client.post(f"{V}/auth/otp/verify", json={"phone": "0500009999", "code": f"{i:06d}"}).status_code for i in range(15)]
    assert codes[-1] == 429


def test_sender_cannot_fake_their_address_to_dodge_the_limit(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "trusted_proxies", 1, raising=False)
    codes = [client.post(f"{V}/auth/otp/request", json={"phone": f"05514{i:05d}"},
                         headers={"X-Forwarded-For": f"9.9.9.{i}, 5.5.5.5"}).status_code for i in range(22)]
    assert codes[-1] == 429
    with Session(get_engine()) as db:
        assert set(db.scalars(select(OtpChallenge.ip).where(OtpChallenge.phone.like("+96655140%")))) == {"5.5.5.5"}


def test_signing_out_stops_notifications_on_that_phone(client):
    h = login(client, "0551300073")
    tok = "ExponentPushToken[oldphone]"
    client.post(f"{V}/push-token", headers=h, json={"token": tok})
    client.post(f"{V}/auth/logout", headers=h, json={"push_token": tok})
    with Session(get_engine()) as db:
        assert db.scalar(select(PushToken.id).where(PushToken.token == tok)) is None


# ---------- privacy ----------
@pytest.mark.parametrize("text", ["كلمني 0551234567", "055.123.4567", "٠٥٥ ١٢٣ ٤٥٦٧", "۰۵۵۱۲۳۴۵۶۷", "0 5 5 1 2 3 4 5 6 7", "+966-55-123-4567",
                                  "055\u200b1234567", "055_123_4567", "0112345678", "920012345", "t.me/warsha", "warsha@gmail.com", "myshop.com"])
def test_contacts_are_hidden(text):
    from app.services import mask_contacts
    assert "محجوب" in mask_contacts(text)


@pytest.mark.parametrize("text", ["الموعد 05/12/2026 10:30", "5-12-2026 الساعة 10", "السعر 500 600 700", "مقاس 265/65R17", "90915-YZZD2", "زيت 5W-30 بـ 185 ريال"])
def test_ordinary_text_is_left_alone(text):
    from app.services import mask_contacts
    assert mask_contacts(text) == text


def test_no_way_around_the_hidden_numbers(client):
    """Names, cancellation reasons, price notes and product names used to pass phone numbers through."""
    cust = login(client, "0551300080", name="0551300080")
    car, ws = _car(client, cust), _ws(client)
    sd = client.get(f"{V}/services").json()[-1]["id"]
    client.post(f"{V}/partner/offers", headers=ws, json={"service_def_id": sd, "price": 77, "includes": "اتصل 0500000001 أرخص"})
    pid, shop = _shop(client, name="فلتر 0500000006")
    assert "0500000001" not in client.get(f"{V}/offers").text and "0500000006" not in client.get(f"{V}/products", params={"kind": "parts"}).text
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 100), "car_id": car}).json()
    assert "0551300080" not in client.get(f"{V}/orders/{o['id']}", headers=ws).text
    client.patch(f"{V}/me", headers=cust, json={"name": "٠٥٥١٣٠٠٠٨٠ سعد"})
    assert "0551300080" not in client.get(f"{V}/orders/{o['id']}", headers=ws).text and "٠٥٥١٣٠٠٠٨٠" not in client.get(f"{V}/orders/{o['id']}", headers=ws).text
    client.post(f"{V}/orders/{o['id']}/cancel", headers=ws, json={"reason": "كلمني على 0500000001"})
    assert "0500000001" not in client.get(f"{V}/orders/{o['id']}", headers=cust).text


def test_deleting_an_account_never_swallows_money_and_clears_traces(client):
    admin, cust = _admin(client), login(client, "0551300081", name="سعد")
    car = _car(client, cust)
    uid = _uid(client, cust)
    pid, shop = _shop(client)
    o = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car, "delivery_option": "to_customer",
                                                        "delivery_address": "حي العريجاء شارع 5", "note": "بيتي جنب المسجد"}).json()
    client.post(f"{V}/orders/{o['id']}/cancel", headers=cust, json={})
    client.post(f"{V}/support", headers=cust, json={"body": "اسمي سعد"})
    client.post(f"{V}/push-token", headers=cust, json={"token": "ExponentPushToken[gone]"})
    _topup(client, admin, cust, 500, "DEL-1")
    assert client.delete(f"{V}/me", headers=cust).status_code == 409  # 500 SAR of theirs is still here
    client.post(f"{V}/me/wallet/withdraw-request", headers=cust, json={"amount": 500})
    assert client.delete(f"{V}/me", headers=cust).status_code == 409  # and now on its way out
    client.post(f"{V}/admin/withdrawals/{_withdraws(client, admin)[0]['id']}", headers=admin, json={"confirm": True})
    assert client.delete(f"{V}/me", headers=cust).status_code == 200
    from app.models import SupportMessage
    with Session(get_engine()) as db:
        row = db.get(Order, o["id"])
        assert (row.delivery_address, row.customer_note, row.tow_address) == ("", "", "")
        assert db.scalar(select(SupportMessage.id).where(SupportMessage.subject_id == uid, SupportMessage.role == "customer")) is None
        assert db.scalar(select(PushToken.id).where(PushToken.role == "customer", PushToken.subject_id == uid)) is None
        assert db.get(User, uid).phone is None


def test_chat_cannot_be_flooded(client):
    cust = login(client, "0551300082")
    car = _car(client, cust)
    o = client.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(client, 100), "car_id": car}).json()
    codes = [client.post(f"{V}/orders/{o['id']}/messages", headers=cust, json={"body": "هلا"}).status_code for _ in range(35)]
    assert codes[0] == 201 and codes[-1] == 429
