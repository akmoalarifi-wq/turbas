from tests.conftest import login
from tests.test_flow import _car


def test_note_and_conversations(client):
    cust = login(client, "0551239001", name="فهد العتيبي")
    car = _car(client, cust)
    offer = client.get("/api/v1/offers").json()[0]
    o = client.post("/api/v1/orders", headers=cust, json={"offer_id": offer["id"], "car_id": car,
                                                           "note": "صوت طقطقة من الأمام، كلمني 0551234567"}).json()
    assert o["note"].startswith("صوت طقطقة") and "0551234567" not in o["note"]
    convs = client.get("/api/v1/orders/conversations", headers=cust).json()
    assert convs[0]["order_id"] == o["id"] and convs[0]["has_messages"] is False and convs[0]["with"] == offer["provider"]["code"]
    client.post(f"/api/v1/orders/{o['id']}/messages", headers=cust, json={"body": "متى أجيب السيارة؟"})
    ws = login(client, "0500000001" if offer["provider"]["code"] == "WR-1001" else "0500000002", role="partner")
    pc = client.get("/api/v1/orders/conversations", headers=ws).json()
    row = next(r for r in pc if r["order_id"] == o["id"])
    assert row["with"] == "فهد" and row["last_message"] == "متى أجيب السيارة؟" and row["last_from"] == "customer"
    seen = client.get(f"/api/v1/orders/{o['id']}", headers=ws).json()
    assert seen["note"].startswith("صوت طقطقة")
    # another customer sees nothing of it
    other = login(client, "0551239002")
    assert client.get("/api/v1/orders/conversations", headers=other).json() == []


def test_support_chat(client):
    cust = login(client, "0551239003", name="سلمان")
    first = client.get("/api/v1/support", headers=cust).json()
    assert first["messages"] == [] and first["welcome"]
    assert client.post("/api/v1/support", headers=cust, json={"body": "ما وصلني رمز"}).status_code == 201
    admin = login(client, "0555555555", role="admin")
    threads = client.get("/api/v1/admin/support", headers=admin).json()
    t = next(x for x in threads if x["role"] == "customer" and x["waiting"])
    assert client.post(f"/api/v1/admin/support/customer/{t['subject_id']}", headers=admin, json={"body": "وصلك الحين؟"}).status_code == 201
    msgs = client.get("/api/v1/support", headers=cust).json()["messages"]
    assert [m["from"] for m in msgs] == ["me", "support"]
    # customers can't use the admin side, and nobody replies into an empty thread
    assert client.get("/api/v1/admin/support", headers=cust).status_code in (401, 403)
    assert client.post("/api/v1/admin/support/customer/99999", headers=admin, json={"body": "x"}).status_code == 404
    ws = login(client, "0500000002", role="partner")
    assert client.post("/api/v1/support", headers=ws, json={"body": "أبي أغير موقع الورشة"}).status_code == 201
    assert client.get("/api/v1/support", headers=ws).json()["messages"][0]["from"] == "me"
