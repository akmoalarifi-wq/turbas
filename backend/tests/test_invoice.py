import base64

from tests.conftest import add_part_photos, login
from tests.test_flow import _car


def _tlv(b64):
    raw, out, i = base64.b64decode(b64), {}, 0
    while i < len(raw):
        tag, ln = raw[i], raw[i + 1]
        out[tag] = raw[i + 2:i + 2 + ln].decode()
        i += 2 + ln
    return out


def test_invoice_after_delivery_and_payment(client):
    admin = login(client, "0555555555", role="admin")
    # give WR-1001 a VAT number so it issues simplified tax invoices
    pid = next(p["id"] for p in client.get("/api/v1/admin/partners", headers=admin).json() if p["code"] == "WR-1001")
    cust = login(client, "0551236001")
    car = _car(client, cust)
    off = next(o for o in client.get("/api/v1/offers").json() if o["provider"]["code"] == "WR-1001")
    ws = login(client, "0500000001", role="partner")
    o = client.post("/api/v1/orders", headers=cust, json={"offer_id": off["id"], "car_id": car}).json()
    assert client.get(f"/api/v1/orders/{o['id']}/invoice", headers=cust).status_code == 404  # not yet
    client.post(f"/api/v1/orders/{o['id']}/confirm", headers=ws)
    client.post(f"/api/v1/orders/{o['id']}/addons", headers=ws, json={"kind": "parts", "title": "حساس فرامل", "price": 115})
    a = client.get(f"/api/v1/orders/{o['id']}", headers=cust).json()["addons"][0]
    client.post(f"/api/v1/orders/{o['id']}/addons/{a['id']}/accept", headers=cust)
    add_part_photos(client, ws, o["id"])
    client.post(f"/api/v1/orders/{o['id']}/deliver", headers=ws)
    client.post(f"/api/v1/orders/{o['id']}/cash-received", headers=ws)
    inv = client.get(f"/api/v1/orders/{o['id']}/invoice", headers=cust).json()
    total = off["price"] + 115
    assert inv["total"] == total and round(sum(line["amount"] for line in inv["lines"]), 2) == total
    assert inv["number"].startswith("WR-1001-") and inv["seller_name"]
    # same invoice for the workshop, and it doesn't change
    again = client.get(f"/api/v1/orders/{o['id']}/invoice", headers=ws).json()
    assert again["number"] == inv["number"] and again["uuid"] == inv["uuid"]
    if inv["kind"] == "simplified_tax":
        assert round(inv["vat_amount"], 2) == round(total * 15 / 115, 2)
        q = _tlv(inv["qr"])
        assert q[1] == inv["seller_name"] and q[4] == f"{total:.2f}"
    else:
        assert inv["vat_amount"] == 0 and inv["qr"] == ""
    assert client.get(f"/api/v1/orders/{o['id']}/invoice", headers=login(client, "0551236002")).status_code == 404
    assert pid


def test_vat_partner_gets_tax_invoice(client):
    admin = login(client, "0555555555", role="admin")
    areas = client.get("/api/v1/areas").json()
    bad = client.post("/api/v1/admin/partners", headers=admin, json={"kind": "workshop", "legal_name": "ورشة ضريبية",
          "phone": "0500000077", "area_id": areas[0]["id"], "vat_number": "123"})
    assert bad.status_code == 422
    r = client.post("/api/v1/admin/partners", headers=admin, json={"kind": "workshop", "legal_name": "ورشة ضريبية",
                    "phone": "0500000077", "area_id": areas[0]["id"], "vat_number": "300000000000003"})
    assert r.status_code in (200, 201)
    ws = login(client, "0500000077", role="partner")
    roots = client.get("/api/v1/categories").json()
    diag = next(c["id"] for c in roots if c["slug"] == "diagnostics")
    board = client.get("/api/v1/partner/price-board", headers=ws, params={"category_id": diag}).json()
    client.post("/api/v1/partner/offers/bulk", headers=ws, json={"rows": [{"service_def_id": board[0]["service_def_id"], "price": 115}]})
    cust = login(client, "0551236003")
    car = _car(client, cust)
    me = client.get("/api/v1/partner/me", headers=ws).json()
    off = next(o for o in client.get("/api/v1/offers", params={"service_def_id": board[0]["service_def_id"]}).json()
               if o["provider"]["code"] == me["code"])
    o = client.post("/api/v1/orders", headers=cust, json={"offer_id": off["id"], "car_id": car}).json()
    for step in ("confirm", "deliver", "cash-received"):  # inspection: no photos needed
        assert client.post(f"/api/v1/orders/{o['id']}/{step}", headers=ws).status_code == 200
    inv = client.get(f"/api/v1/orders/{o['id']}/invoice", headers=cust).json()
    assert inv["kind"] == "simplified_tax" and inv["vat_amount"] == 15 and inv["total_excl_vat"] == 100
    q = _tlv(inv["qr"])
    assert q[2] == "300000000000003" and q[5] == "15.00" and q[3].endswith("Z")
