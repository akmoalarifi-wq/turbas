import json

from app import push
from app.payments import FakeProvider
from tests.conftest import login
from tests.test_flow import _car, _offer


def _webhook(c, payload, sig=None):
    body = json.dumps(payload).encode()
    return c.post("/api/v1/payments/webhook", content=body,
                  headers={"X-Signature": sig if sig is not None else FakeProvider.sign(body)})


def test_card_payment_needs_signed_webhook(client):
    cust = login(client, "0551240001")
    car = _car(client, cust)
    offer = _offer(client)[0]
    o = client.post("/api/v1/orders", headers=cust,
                    json={"offer_id": offer["id"], "car_id": car, "payment_method": "apple_pay"}).json()
    r = client.post(f"/api/v1/orders/{o['id']}/pay", headers=cust)
    assert r.status_code == 200
    ref = f"fake_{o['id']}"
    ev = {"order_id": o["id"], "reference": ref, "status": "paid", "amount": o["total"]}
    assert _webhook(client, ev, sig="forged").status_code == 401
    assert _webhook(client, {**ev, "amount": 1}).status_code == 409
    assert _webhook(client, ev).status_code == 200
    assert client.get(f"/api/v1/orders/{o['id']}", headers=cust).json()["payment_status"] == "paid"
    # partner can't mark a card order as cash
    part = login(client, "0500000002", role="partner")
    assert client.post(f"/api/v1/orders/{o['id']}/cash-received", headers=part).status_code == 409


def test_push_on_new_order_and_status(client):
    push.sent.clear()
    cust = login(client, "0551240002")
    part = login(client, "0500000002", role="partner")
    assert client.post("/api/v1/push-token", headers=part, json={"token": "ExponentPushToken[partnerA]"}).status_code == 200
    assert client.post("/api/v1/push-token", headers=cust, json={"token": "ExponentPushToken[custA]"}).status_code == 200
    assert client.post("/api/v1/push-token", headers=cust, json={"token": "javascript:alert(1)"}).status_code == 422
    car = _car(client, cust)
    offer = _offer(client)[0]
    oid = client.post("/api/v1/orders", headers=cust, json={"offer_id": offer["id"], "car_id": car}).json()["id"]
    client.post(f"/api/v1/orders/{oid}/confirm", headers=part)
    to = [m["to"] for m in push.sent]
    assert "ExponentPushToken[partnerA]" in to and "ExponentPushToken[custA]" in to
