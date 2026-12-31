"""Second security review, Dec 31 2026: one test per hole found after the wallet, refund, tow and genuine-parts changes."""
import random
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_engine
from app.models import (
    AuthSession, Order, OtpChallenge, PartnerPenalty, PointsEntry, Product, TopupRequest, User, WalletEntry, utcnow,
)
from app.sms import ConsoleSms
from tests.conftest import PNG, add_part_photos, back_genuine, login
from tests.test_decisions import _age, _deliver, _statement, _ws_id
from tests.test_fleet import _setup_company, _topup, _wallet
from tests.test_flow import _car
from tests.test_review import _admin as _admin_login
from tests.test_review import _priced, _race, _shop, _stock, _uid, _ws, pg_only

V = "/api/v1"


def _admin(c):
    if not hasattr(c, "admin_login"):
        c.admin_login = _admin_login(c)
    return c.admin_login


def _job(c, cust, car, price, **kw):
    r = c.post(f"{V}/orders", headers=cust, json={"offer_id": _priced(c, price), "car_id": car, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _refunded_cash_order(c, phone, price=300):
    cust = login(c, phone)
    o = _job(c, cust, _car(c, cust), price)
    _deliver(c, _ws(c), o["id"])
    c.post(f"{V}/orders/{o['id']}/objection", headers=cust, json={"reason": "الشغل خربان"})
    ob = next(x for x in c.get(f"{V}/admin/objections", headers=_admin(c)).json() if x["order_id"] == o["id"])
    assert c.post(f"{V}/admin/objections/{ob['id']}", headers=_admin(c), json={"decision": "refund"}).status_code == 200
    return cust, o


def _waiting(c, oid):
    return next((x for x in c.get(f"{V}/admin/refunds", headers=_admin(c)).json() if x["order_id"] == oid), None)


# ---------- cash refunds ----------
def test_a_workshop_cannot_wipe_out_a_refund_by_recording_the_cash_again(client):
    cust, o = _refunded_cash_order(client, "0551500001")
    assert client.post(f"{V}/orders/{o['id']}/cash-received", headers=_ws(client)).status_code == 409
    assert _waiting(client, o["id"])["paid"] is False
    client.post(f"{V}/admin/refunds/{o['id']}", headers=_admin(client), json={"how": "cash"})
    assert client.post(f"{V}/orders/{o['id']}/cash-received", headers=_ws(client)).status_code == 409
    line = next(x for x in _statement(client, _ws_id(client))["lines"] if x["order_id"] == o["id"])
    assert line["net"] == -300


def test_the_workshop_owes_a_cash_refund_from_the_moment_it_is_decided(client):
    cust, o = _refunded_cash_order(client, "0551500002")
    line = next(x for x in _statement(client, _ws_id(client))["lines"] if x["order_id"] == o["id"])
    assert line["net"] == -300  # before Terbas pays the workshop anything else


def test_cash_paid_first_then_cancelled_is_waiting_for_the_admin_and_owed(client):
    cust, ws = login(client, "0551500003"), _ws(client)
    o = _job(client, cust, _car(client, cust), 250)
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    client.post(f"{V}/orders/{o['id']}/cash-received", headers=ws)
    assert client.post(f"{V}/orders/{o['id']}/cancel", headers=cust, json={}).json()["payment_status"] == "refund_pending"
    row = _waiting(client, o["id"])
    assert row and row["amount"] == 250 and not row["paid"]
    before = _statement(client, _ws_id(client))
    assert next(x for x in before["lines"] if x["order_id"] == o["id"])["net"] == -250
    assert client.post(f"{V}/admin/refunds/{o['id']}", headers=_admin(client), json={"how": "transfer"}).status_code == 200
    assert _statement(client, _ws_id(client))["balance"] == before["balance"]


def test_a_free_job_leaves_no_cash_refund_waiting(client):
    cust, ws = login(client, "0551500004"), _ws(client)
    o = _job(client, cust, _car(client, cust), 0)
    _deliver(client, ws, o["id"], cash=False)
    client.post(f"{V}/orders/{o['id']}/objection", headers=cust, json={"reason": "ما اشتغلوا"})
    ob = next(x for x in client.get(f"{V}/admin/objections", headers=_admin(client)).json() if x["order_id"] == o["id"])
    client.post(f"{V}/admin/objections/{ob['id']}", headers=_admin(client), json={"decision": "refund"})
    assert _waiting(client, o["id"]) is None


def test_cash_the_workshop_never_recorded_is_seen_and_the_admin_can_record_it(client):
    cust, ws = login(client, "0551500005"), _ws(client)
    o = _job(client, cust, _car(client, cust), 200)
    _deliver(client, ws, o["id"], cash=False)
    assert client.get(f"{V}/admin/stats", headers=_admin(client)).json()["cash_not_recorded"] == {"count": 1, "total": 200}
    assert client.post(f"{V}/orders/{o['id']}/cash-received", headers=_admin(client)).status_code == 200
    assert client.get(f"{V}/admin/stats", headers=_admin(client)).json()["cash_not_recorded"]["count"] == 0


# ---------- the objection window can't be run down ----------
def test_recording_the_cash_late_does_not_use_up_the_customers_window(client):
    cust, ws = login(client, "0551500006"), _ws(client)
    o = _job(client, cust, _car(client, cust), 200)
    _deliver(client, ws, o["id"], cash=False)
    _age(o["id"], 5)
    client.post(f"{V}/orders/{o['id']}/cash-received", headers=ws)
    assert client.post(f"{V}/orders/{o['id']}/objection", headers=cust, json={"reason": "الصوت رجع"}).status_code == 201


def test_delivered_before_the_appointment_counts_from_the_appointment(client):
    cust, ws = login(client, "0551500007"), _ws(client)
    when = utcnow() + timedelta(days=6)
    o = _job(client, cust, _car(client, cust), 200, appointment_at=when.isoformat())
    _deliver(client, ws, o["id"])
    with Session(get_engine()) as db:
        assert db.get(Order, o["id"]).objection_until >= when + timedelta(days=2, hours=23)


# ---------- top-ups while the switch is off ----------
def test_no_way_to_top_up_while_the_switch_is_off(client):
    a = _admin(client)
    admin, mgr, _ = _setup_company(client)
    cust = login(client, "0551500010")
    client.post(f"{V}/me/wallet/topup-request", headers=cust, json={"amount": 500})
    t = next(x for x in client.get(f"{V}/admin/topups", headers=a).json() if x["status"] == "pending")
    client.put(f"{V}/admin/topups", headers=a, json={"on": False})
    assert client.post(f"{V}/me/wallet/topup-request", headers=cust, json={"amount": 500}).status_code == 409
    assert client.post(f"{V}/admin/topups/{t['id']}", headers=a, json={"confirm": True, "bank_ref": "OFF-1"}).status_code == 409
    assert _wallet(client, cust) == (0, 0)
    assert client.post(f"{V}/admin/topups/{t['id']}", headers=a, json={"confirm": False}).status_code == 200  # can still turn it down
    cid = client.get(f"{V}/company", headers=mgr).json()["company"]["id"]
    assert client.post(f"{V}/admin/companies/{cid}/payment", headers=a, json={"amount": 5000}).status_code == 409
    assert client.get(f"{V}/me", headers=mgr).json()["wallet"] == 0
    assert client.put(f"{V}/admin/rates/topups_on", headers=a, json={"percent": 1}).status_code == 404


def test_a_companys_payment_settles_its_debt_and_no_more(client):
    a, mgr, _ = _setup_company(client, billing="monthly", credit_limit=5000)
    car = _car(client, mgr)
    _job(client, mgr, car, 400)
    cid = client.get(f"{V}/company", headers=mgr).json()["company"]["id"]
    assert client.post(f"{V}/admin/companies/{cid}/payment", headers=a, json={"amount": 401}).status_code == 409
    assert client.post(f"{V}/admin/companies/{cid}/payment", headers=a, json={"amount": 400}).json()["balance"] == 0


def test_nothing_comes_out_of_the_wallet(client):
    cust = login(client, "0551500011")
    _topup(client, _admin(client), cust, 500, "OUT-1")
    for path in ("/me/wallet/withdraw-request", "/me/wallet/withdraw-quote", "/me/wallet/withdraw", "/me/wallet/transfer"):
        assert client.post(V + path, headers=cust, json={"amount": 100}).status_code in (404, 405)
    assert client.get(f"{V}/admin/withdrawals", headers=_admin(client)).status_code in (404, 405)
    assert client.post(f"{V}/me/wallet/topup-request", headers=cust, json={"amount": -500}).status_code == 422
    assert _wallet(client, cust) == (500, 15)


# ---------- numbers that aren't numbers ----------
def _raw(c, method, path, who, text):
    return c.request(method, V + path, headers={**who, "Content-Type": "application/json"}, content=text)


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity"])
def test_not_a_number_is_refused_everywhere(client, bad):
    cust, ws, a = login(client, "0551500012"), _ws(client), _admin(client)
    sd = client.get(f"{V}/services").json()[0]["id"]
    assert _raw(client, "POST", "/partner/offers", ws, f'{{"service_def_id": {sd}, "price": {bad}}}').status_code == 422
    assert client.get(f"{V}/offers").status_code == 200  # one bad price used to be able to take the whole list down
    pid, shop = _shop(client)
    assert _raw(client, "PATCH", "/partner/products/bulk", shop, f'{{"rows": [{{"id": {pid}, "price": {bad}}}]}}').status_code == 422
    assert client.get(f"{V}/products", params={"kind": "parts"}).status_code == 200
    assert _raw(client, "POST", "/me/wallet/topup-request", cust, f'{{"amount": {bad}}}').status_code == 422
    assert client.get(f"{V}/admin/topups", headers=a).status_code == 200
    o = _job(client, cust, _car(client, cust), 100)
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    assert _raw(client, "POST", f"/orders/{o['id']}/addons", ws, f'{{"kind": "parts", "title": "قطعة", "price": {bad}}}').status_code == 422
    assert client.get(f"{V}/orders/{o['id']}", headers=cust).status_code == 200


# ---------- genuine parts ----------
def test_an_approved_invoice_does_not_move_to_another_part(client):
    pid, shop = _shop(client, name="فلتر", part_number="AAA-1", price=30, grade="أصلي")
    back_genuine(client, shop, pid, quantity=500)
    r = client.put(f"{V}/partner/products/{pid}", headers=shop, json={"kind": "parts", "name": "كمبيوتر مكينة", "part_number": "ZZZ-9", "price": 3000})
    assert r.status_code == 409
    seen = next(x for x in client.get(f"{V}/products", params={"kind": "parts"}).json() if x["id"] == pid)
    assert seen["name"] == "فلتر" and seen["part_number"] == "AAA-1"
    # price and stock still change, and saving the form as it was is fine
    ok = client.put(f"{V}/partner/products/{pid}", headers=shop, json={"kind": "parts", "name": "فلتر", "part_number": "AAA-1", "price": 35, "stock": 9})
    assert ok.status_code == 200 and _stock(pid) == 9


@pytest.mark.parametrize("grade", ["أصلي وكالة", "أصـلي", "original", "OEM", "أصلي 100%", "ا ص ل ي"])
def test_genuine_cannot_be_claimed_in_other_words(client, grade):
    shop = login(client, "0500000006", role="partner")
    r = client.post(f"{V}/partner/products", headers=shop, json={"kind": "parts", "name": "قطعة", "price": 10, "stock": 1, "grade": grade})
    if r.status_code == 201:
        seen = next(x for x in client.get(f"{V}/products", params={"kind": "parts"}).json() if x["id"] == r.json()["id"])
        assert seen["grade"] in ("تجاري", "")
    else:
        assert r.status_code == 422


def test_the_name_does_not_say_genuine_without_an_invoice(client):
    pid, shop = _shop(client, name="فحمات تويوتا أصلية", grade="أصلي", price=100)
    cust = login(client, "0551500013")
    car = _car(client, cust)
    listed = lambda: next(x for x in client.get(f"{V}/products", params={"kind": "parts"}).json() if x["id"] == pid)  # noqa: E731
    assert listed()["name"] == "فحمات تويوتا" and listed()["grade"] == "تجاري"
    assert client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car}).json()["title"] == "فحمات تويوتا"
    back_genuine(client, shop, pid, quantity=5)
    assert listed()["name"] == "فحمات تويوتا أصلية"


def test_a_customer_who_saw_genuine_never_gets_commercial_silently(client):
    pid, shop = _shop(client, grade="أصلي", price=100, stock=10)
    back_genuine(client, shop, pid, quantity=1)
    cust = login(client, "0551500014")
    car = _car(client, cust)
    r = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car, "quantity": 2})
    assert r.status_code == 409 and _stock(pid) == 10  # only one is genuine
    first = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car, "expected_grade": "أصلي"}).json()
    assert first["genuine"] is True
    # the list was opened before the last genuine one was sold
    assert client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car, "expected_grade": "أصلي"}).status_code == 409


def test_one_fraud_case_is_one_penalty(client):
    pid, shop = _shop(client, price=300, grade="أصلي")
    back_genuine(client, shop, pid, quantity=3)
    sid = client.get(f"{V}/partner/me", headers=shop).json()["id"]
    cust = login(client, "0551500015")
    o = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": _car(client, cust)}).json()
    for step in ("confirm", "deliver", "cash-received"):
        client.post(f"{V}/orders/{o['id']}/{step}", headers=shop)
    body = {"order_id": o["id"], "reason": "القطعة تجارية مو أصلية", "evidence": "تقرير الوكيل"}
    assert client.post(f"{V}/admin/partners/{sid}/fraud", headers=_admin(client), json=body).status_code == 201
    assert client.post(f"{V}/admin/partners/{sid}/fraud", headers=_admin(client), json=body).status_code == 409
    with Session(get_engine()) as db:
        assert db.scalar(select(func.count()).select_from(PartnerPenalty)) == 1


# ---------- money that would get stuck ----------
def test_admin_can_undo_a_job_a_suspended_workshop_left_halfway(client):
    cust, ws, a = login(client, "0551500016"), _ws(client), _admin(client)
    car = _car(client, cust)
    _topup(client, a, cust, 500, "STUCK-1")
    o = _job(client, cust, car, 300, payment_method="wallet")
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    client.post(f"{V}/orders/{o['id']}/start", headers=ws)
    wid = _ws_id(client)
    client.post(f"{V}/admin/partners/{wid}/active?active=false", headers=a)
    assert client.post(f"{V}/orders/{o['id']}/cancel", headers=cust, json={}).status_code == 409
    assert client.post(f"{V}/orders/{o['id']}/cancel", headers=a, json={"reason": "الورشة توقفت"}).status_code == 200
    assert _wallet(client, cust) == (500, 15)


def test_account_stays_until_its_money_and_objection_are_settled(client):
    cust, o = _refunded_cash_order(client, "0551500017")
    assert client.delete(f"{V}/me", headers=cust).status_code == 409  # Terbas still has to reach them to pay it back
    client.post(f"{V}/admin/refunds/{o['id']}", headers=_admin(client), json={"how": "cash"})
    assert client.delete(f"{V}/me", headers=cust).status_code == 200
    other = login(client, "0551500018")
    o = _job(client, other, _car(client, other), 100)
    _deliver(client, _ws(client), o["id"])
    client.post(f"{V}/orders/{o['id']}/objection", headers=other, json={"reason": "ما ضبط"})
    assert client.delete(f"{V}/me", headers=other).status_code == 409


def test_the_admin_cannot_delete_their_own_way_in(client):
    me = login(client, "0555555555")  # the admin's number, signed in to the customer app
    assert client.delete(f"{V}/me", headers=me).status_code == 409
    assert client.get(f"{V}/admin/stats", headers=_admin(client)).status_code == 200


def test_card_money_for_an_undone_order_is_owed_back(client):
    from tests.test_payments import _webhook
    cust = login(client, "0551500019")
    o = _job(client, cust, _car(client, cust), 100, payment_method="mada")
    client.post(f"{V}/orders/{o['id']}/pay", headers=cust)
    with Session(get_engine()) as db:
        db.get(Order, o["id"]).status = "refunded"
        db.commit()
    assert client.post(f"{V}/orders/{o['id']}/pay", headers=cust).status_code == 409
    _webhook(client, {"order_id": o["id"], "reference": f"fake_{o['id']}", "status": "paid", "amount": 100})
    assert client.get(f"{V}/orders/{o['id']}", headers=cust).json()["payment_status"] == "refund_pending"


# ---------- start-up, size and picture safety ----------
@pytest.mark.parametrize("env", ["production", "PROD", "staging", ""])
def test_a_misspelled_environment_does_not_start(env):
    """Anything but the exact word skipped every production check: sample secret, top-ups on."""
    with pytest.raises(ValueError):
        Settings(env=env, database_url="sqlite://")


def test_a_huge_request_is_refused_without_reading_it(client):
    big = b'{"phone": "' + b"5" * (6 * 1024 * 1024) + b'"}'
    r = client.post(f"{V}/auth/otp/request", content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413

    def pieces():
        for _ in range(12):
            yield b"5" * (512 * 1024)
    r = client.post(f"{V}/auth/otp/request", content=pieces(), headers={"Content-Type": "application/json"})  # no size given
    assert r.status_code == 413


def _jpeg_with_location():
    tiff = b"MM\x00\x2a\x00\x00\x00\x08" + b"\x00\x02" + b"\x01\x12\x00\x03\x00\x00\x00\x01\x00\x06\x00\x00" + \
        b"\x88\x25\x00\x04\x00\x00\x00\x01\x00\x00\x00\x26" + b"\x00\x00\x00\x00" + b"GPS24.5312N46.6011E"
    exif = b"Exif\x00\x00" + tiff
    xmp = b"http://ns.adobe.com/xap/1.0/\x00<x>exif:GPSLatitude=24,31.8N</x>"
    seg = lambda m, d: b"\xff" + bytes([m]) + struct.pack(">H", len(d) + 2) + d  # noqa: E731
    return b"\xff\xd8" + seg(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00") + seg(0xE1, exif) + seg(0xE1, xmp) + \
        seg(0xFE, "كلمني 0551234567".encode()) + seg(0xDB, b"\x00" * 65) + seg(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\x11\x22\xff\x00\x33" + b"\xff\xd9"


def _png_with_text():
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)) + \
        chunk(b"eXIf", b"GPS24.5312N") + chunk(b"tEXt", b"Comment\x00GPS24.5312N") + \
        chunk(b"IDAT", zlib.compress(b"\x00\x00")) + chunk(b"IEND", b"")


def _webp_with_exif():
    chunk = lambda t, d: t + struct.pack("<I", len(d)) + d + (b"\x00" if len(d) % 2 else b"")  # noqa: E731
    body = b"WEBP" + chunk(b"VP8X", bytes([0x0C]) + b"\x00" * 9) + chunk(b"VP8 ", b"PIXELS!!") + \
        chunk(b"EXIF", b"GPS24.5312N") + chunk(b"XMP ", b"GPS24.5312N!")
    return b"RIFF" + struct.pack("<I", len(body)) + body


@pytest.mark.parametrize("make,keep", [(_jpeg_with_location, b"\x11\x22\xff\x00\x33"), (_png_with_text, b"IDAT"), (_webp_with_exif, b"PIXELS!!")])
def test_photos_do_not_give_away_where_they_were_taken(client, make, keep):
    pid, shop = _shop(client)
    r = client.post(f"{V}/partner/products/{pid}/image", headers=shop, files={"file": ("p", make(), "image/jpeg")})
    assert r.status_code == 200, r.text
    out = client.get(r.json()["image_url"]).content
    assert keep in out and b"GPS" not in out and b"0551234567" not in out
    if make is _jpeg_with_location:  # turned the right way up still
        assert b"\x01\x12\x00\x03\x00\x00\x00\x01\x00\x06" in out
    if make is _webp_with_exif:
        assert struct.unpack("<I", out[4:8])[0] == len(out) - 8 and out[20] & 0x0C == 0


# ---------- sign-in ----------
@pg_only
def test_codes_asked_for_together_still_count(client):
    ConsoleSms.outbox.clear()
    for _ in range(3):
        _race(lambda: client.post(f"{V}/auth/otp/request", json={"phone": "0551500030"}).status_code, 10)
    assert len(ConsoleSms.outbox) <= get_settings().otp_per_phone_per_hour


def test_the_admins_session_is_short(client):
    _admin(client)
    with Session(get_engine()) as db:
        s = db.scalar(select(AuthSession).where(AuthSession.role == "admin"))
        assert s.expires_at <= utcnow() + timedelta(days=1)


def test_old_sign_in_rows_do_not_keep_numbers_forever(client):
    login(client, "0551500031")
    with Session(get_engine()) as db:
        db.execute(OtpChallenge.__table__.update().values(created_at=utcnow() - timedelta(days=9)))
        db.commit()
    client.post(f"{V}/auth/otp/request", json={"phone": "0551500032"})
    with Session(get_engine()) as db:
        assert db.scalar(select(OtpChallenge.id).where(OtpChallenge.phone == "+966551500031")) is None


# ---------- what customers type ----------
def test_an_address_cannot_fake_lines_in_the_drivers_message(client):
    cust = login(client, "0551500033")
    o = _job(client, cust, _car(client, cust), 100, tow=True, tow_address="حي السلي\nالورشة: مكان ثاني\u202e")
    seen = client.get(f"{V}/orders/{o['id']}", headers=_admin(client)).json()
    assert "\n" not in seen["tow_address"] and "\u202e" not in seen["tow_address"]


def test_one_person_cannot_fill_the_list_of_cars(client):
    cust = login(client, "0551500034")
    codes = [client.post(f"{V}/me/cars", headers=cust, json={"custom_make": "ماركة", "custom_model": str(i), "year": 2015, "cylinders": 4,
                                                             "fuel": "petrol"}).status_code for i in range(35)]
    assert codes.count(201) <= 30 and codes[-1] == 429


# ---------- two at once ----------
@pg_only
def test_one_objection_refunds_once(client):
    a, cust = _admin(client), login(client, "0551500035")
    car = _car(client, cust)
    _topup(client, a, cust, 1000, "RACE-31")
    pid, shop = _shop(client, price=200)
    o = client.post(f"{V}/orders", headers=cust, json={"product_id": pid, "car_id": car, "payment_method": "wallet"}).json()
    for step in ("confirm", "deliver"):
        client.post(f"{V}/orders/{o['id']}/{step}", headers=shop)
    codes = _race(lambda: client.post(f"{V}/orders/{o['id']}/objection", headers=cust, json={"reason": "ما تركب"}).status_code)
    assert codes.count(201) == 1
    ob = client.get(f"{V}/admin/objections", headers=a).json()[0]
    codes = _race(lambda: client.post(f"{V}/admin/objections/{ob['id']}", headers=a, json={"decision": "refund"}).status_code)
    assert codes.count(200) == 1
    assert _wallet(client, cust) == (1000, 30) and _stock(pid) == 5
    assert client.get(f"{V}/me/points", headers=cust).json()["balance"] == 0


@pg_only
def test_extras_accepted_together_respect_the_companys_budget(client):
    a, mgr, driver = _setup_company(client, billing="monthly", credit_limit=50000)
    client.patch(f"{V}/company", headers=mgr, json={"monthly_budget": 500, "approval_limit": 5000})
    car, ws = _car(client, mgr), _ws(client)
    jobs = []
    for _ in range(4):
        o = _job(client, driver, car, 100)
        client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
        ad = client.post(f"{V}/orders/{o['id']}/addons", headers=ws, json={"kind": "labor", "title": "شغل", "price": 100}).json()["addons"][0]["id"]
        jobs.append((o["id"], ad))
    gate = Barrier(4)

    def go(j):
        gate.wait()
        return client.post(f"{V}/orders/{j[0]}/addons/{j[1]}/accept", headers=driver).status_code
    with ThreadPoolExecutor(4) as ex:
        codes = list(ex.map(go, jobs))
    assert codes.count(200) == 1


@pg_only
def test_the_same_transfer_confirmed_together_counts_once(client):
    a = _admin(client)
    people = [login(client, f"055150004{i}") for i in range(4)]
    for h in people:
        client.post(f"{V}/me/wallet/topup-request", headers=h, json={"amount": 1000})
    ids = [t["id"] for t in client.get(f"{V}/admin/topups", headers=a).json() if t["status"] == "pending"]
    gate = Barrier(len(ids))

    def go(i):
        gate.wait()
        return client.post(f"{V}/admin/topups/{i}", headers=a, json={"confirm": True, "bank_ref": "SAME-1"}).status_code
    with ThreadPoolExecutor(len(ids)) as ex:
        codes = list(ex.map(go, ids))
    assert codes.count(200) == 1


# ---------- nobody reaches anybody else's ----------
def _routes(c):
    out = set()
    for path, ops in c.get("/openapi.json").json()["paths"].items():
        for m in ops:
            out.add((m.upper(), path))
    return sorted(out)


def test_every_admin_route_is_closed_to_everyone_else(client):
    cust, ws = login(client, "0551500050"), _ws(client)
    n = 0
    for m, path in _routes(client):
        if not path.startswith(f"{V}/admin"):
            continue
        n += 1
        url = path
        for part in ("topup_id", "company_id", "order_id", "did", "oid", "iid", "pid", "req_id", "partner_id", "report_id", "subject_id"):
            url = url.replace("{" + part + "}", "1")
        url = url.replace("{role}", "customer").replace("{key}", "tow_fee")
        assert "{" not in url, url
        assert client.request(m, url, json={}).status_code == 401, (m, path)
        for who in (cust, ws):
            assert client.request(m, url, headers=who, json={}).status_code == 403, (m, path)
    assert n > 35


def test_another_customer_or_shop_reaches_nothing_of_an_order(client):
    cust, ws = login(client, "0551500051"), _ws(client)
    o = _job(client, cust, _car(client, cust), 100)
    client.post(f"{V}/orders/{o['id']}/confirm", headers=ws)
    ad = client.post(f"{V}/orders/{o['id']}/addons", headers=ws, json={"kind": "parts", "title": "قطعة", "price": 5}).json()["addons"][0]["id"]
    others = [login(client, "0551500052"), login(client, "0500000002", role="partner")]
    bodies = {"objection": {"reason": "سبب طويل"}, "cancel-request": {"reason": "سبب طويل"}, "messages": {"body": "x"}, "report": {"reason": "سبب"},
              "review": {"dealing": 5, "quality": 5, "timeliness": 5}, "warranty-review": {"needed_warranty": False},
              "addons": {"kind": "parts", "title": "قطعة", "price": 5}}
    n = 0
    for m, path in _routes(client):
        if not path.startswith(f"{V}/orders/{{order_id}}"):
            continue
        n += 1
        url = path.replace("{order_id}", str(o["id"])).replace("{addon_id}", str(ad)).replace("{kind}", "old_before")
        url = url.replace("{decision}", "accept" if "addons" in url else "approve")
        last = url.split("/")[-1]
        kw = {"files": {"file": ("p.png", PNG, "image/png")}} if "photos" in url else {} if m == "GET" else {"json": bodies.get(last, {})}
        assert client.request(m, url, **kw).status_code == 401, (m, path)
        for who in others:
            assert client.request(m, url, headers=who, **kw).status_code in (403, 404), (m, path)
    assert n > 18
    with Session(get_engine()) as db:
        assert db.get(Order, o["id"]).status == "confirmed"


def test_a_shop_cannot_touch_another_shops_things(client):
    pid, shop = _shop(client)
    offer = _priced(client, 100)
    other_ws, other_shop = login(client, "0500000002", role="partner"), login(client, "0500000010", role="partner")
    assert client.put(f"{V}/partner/offers/{offer}", headers=other_ws, json={"service_def_id": 1, "price": 1}).status_code == 404
    assert client.delete(f"{V}/partner/offers/{offer}", headers=other_ws).status_code == 404
    for call in (lambda: client.get(f"{V}/partner/products/{pid}", headers=other_shop),
                 lambda: client.put(f"{V}/partner/products/{pid}", headers=other_shop, json={"kind": "parts", "name": "x", "price": 1}),
                 lambda: client.delete(f"{V}/partner/products/{pid}", headers=other_shop),
                 lambda: client.post(f"{V}/partner/products/{pid}/duplicate", headers=other_shop),
                 lambda: client.patch(f"{V}/partner/products/bulk", headers=other_shop, json={"rows": [{"id": pid, "price": 1}]})):
        assert call().status_code == 404


# ---------- the books always add up ----------
@pytest.mark.parametrize("seed", range(4))
def test_money_points_and_stock_add_up_whatever_happens(client, seed):
    """Random orders, extras, cancellations, no-shows, objections and refunds. At the end every riyal, point and part is
    where it should be."""
    rnd = random.Random(seed)
    a, ws, cust = _admin(client), _ws(client), login(client, "0551500060")
    car = _car(client, cust)
    _topup(client, a, cust, 5000, f"BOOK-{seed}")
    pid, shop = _shop(client, price=70, stock=500)
    offers = [_priced(client, p) for p in (99.99, 150, 33.35)]
    get_settings().no_show_wait_hours, old = 0, get_settings().no_show_wait_hours
    orders = []
    try:
        for _ in range(45):
            live = [x for x in orders if x[2] not in ("done",)]
            if len(live) < 8 and rnd.random() < 0.45 or not live:
                body = {"car_id": car, "payment_method": rnd.choice(["wallet", "cash"])}
                if rnd.random() < 0.5:
                    body.update(product_id=pid, quantity=rnd.randint(1, 3))
                else:
                    body.update(offer_id=rnd.choice(offers), tow=rnd.random() < 0.3, tow_address="حي السلي", tow_trip=rnd.choice(["one_way", "round"]))
                r = client.post(f"{V}/orders", headers=cust, json=body)
                if r.status_code == 201:
                    orders.append([r.json()["id"], shop if "product_id" in body else ws, "live"])
                continue
            x = rnd.choice(live)
            oid, who = x[0], x[1]
            act = rnd.choice(["confirm", "start", "deliver", "cash-received", "cancel", "no-show", "addon", "objection", "decide", "twice"])
            if act == "cancel":
                client.post(f"{V}/orders/{oid}/cancel", headers=rnd.choice([cust, a]), json={})
            elif act == "addon":
                r = client.post(f"{V}/orders/{oid}/addons", headers=who, json={"kind": "parts", "title": "قطعة", "price": 12.34})
                if r.status_code == 201:
                    client.post(f"{V}/orders/{oid}/addons/{r.json()['addons'][-1]['id']}/accept", headers=cust)
            elif act == "objection":
                client.post(f"{V}/orders/{oid}/objection", headers=cust, json={"reason": "فيه مشكلة"})
            elif act == "decide":
                for ob in client.get(f"{V}/admin/objections", headers=a).json():
                    if ob["status"] == "open":
                        client.post(f"{V}/admin/objections/{ob['id']}", headers=a, json={"decision": rnd.choice(["refund", "release"])})
            elif act == "deliver":
                if who is ws:
                    add_part_photos(client, ws, oid) if client.get(f"{V}/orders/{oid}", headers=ws).json()["status"] in ("confirmed", "in_progress") else None
                client.post(f"{V}/orders/{oid}/deliver", headers=who)
            elif act == "twice":
                for _i in range(2):
                    client.post(f"{V}/orders/{oid}/cash-received", headers=who)
            else:
                client.post(f"{V}/orders/{oid}/{act}", headers=who)
    finally:
        get_settings().no_show_wait_hours = old
    with Session(get_engine()) as db:
        rows = [db.get(Order, x[0]) for x in orders]
        dead = ("cancelled", "refunded")
        spent = sum(o.total for o in rows if o.payment_method == "wallet" and o.status not in dead)
        wallet = sum(e.amount for e in db.scalars(select(WalletEntry).where(WalletEntry.owner_id == _uid(client, cust), WalletEntry.owner_type == "user")))
        assert round(wallet + spent, 2) == 5150
        assert db.get(Product, pid).stock == 500 - sum(o.quantity for o in rows if o.product_id and o.status not in dead)
        pts = {}
        for e in db.scalars(select(PointsEntry)):
            pts[e.order_id] = pts.get(e.order_id, 0) + e.points
        for o in rows:
            if o.status in dead:
                assert pts.get(o.id, 0) == 0
                assert o.payment_status in ("unpaid", "refund_pending", "refunded"), (o.status, o.payment_status)
            assert o.total >= 0
        waiting = {r["order_id"] for r in client.get(f"{V}/admin/refunds", headers=a).json()}
        assert {o.id for o in rows if o.payment_status == "refund_pending" and o.payment_method == "cash"} <= waiting
        assert db.scalar(select(func.count()).select_from(TopupRequest).where(TopupRequest.status == "confirmed")) == 1
        assert db.scalar(select(func.count()).select_from(User).where(User.phone == "+966551500060")) == 1
