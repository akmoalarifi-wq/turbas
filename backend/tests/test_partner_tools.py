from tests.conftest import login


def _cat_id(c, slug):
    roots = c.get("/api/v1/categories").json()
    return next(r["id"] for r in roots if r["slug"] == slug)


def test_price_board_and_bulk(client):
    ws = login(client, "0500000001", role="partner")
    board = client.get("/api/v1/partner/price-board", headers=ws, params={"category_id": _cat_id(client, "brakes")}).json()
    assert any(r["name"] == "تغيير فحمات أمامية" and r["price"] == 150 for r in board)
    rows = [{"service_def_id": r["service_def_id"], "price": 99} for r in board]
    rows[0]["price"] = None
    r = client.post("/api/v1/partner/offers/bulk", headers=ws, json={"rows": rows, "duration_days": 1, "warranty_days": 60})
    assert r.status_code == 200 and r.json()["saved"] == len(rows) - 1
    board2 = client.get("/api/v1/partner/price-board", headers=ws, params={"category_id": _cat_id(client, "brakes")}).json()
    assert board2[0]["price"] is None and all(b["price"] == 99 and b["warranty_days"] == 60 for b in board2[1:])
    # shops can't post workshop prices; duplicates refused
    shop = login(client, "0500000010", role="partner")
    assert client.post("/api/v1/partner/offers/bulk", headers=shop, json={"rows": rows}).status_code == 403
    dup = [rows[1], rows[1]]
    assert client.post("/api/v1/partner/offers/bulk", headers=ws, json={"rows": dup}).status_code == 422


def test_bulk_products_and_duplicate(client):
    shop = login(client, "0500000010", role="partner")
    pid = client.get("/api/v1/partner/products", headers=shop).json()[0]["id"]
    new = client.post(f"/api/v1/partner/products/{pid}/duplicate", headers=shop).json()["id"]
    got = client.get(f"/api/v1/partner/products/{new}", headers=shop).json()
    assert got["stock"] == 0 and got["tire_width"] == 265
    r = client.patch("/api/v1/partner/products/bulk", headers=shop,
                     json={"rows": [{"id": pid, "price": 399, "stock": 2}, {"id": new, "stock": 5}]})
    assert r.status_code == 200
    rows = {x["id"]: x for x in client.get("/api/v1/partner/products", headers=shop).json()}
    assert rows[pid]["price"] == 399 and rows[pid]["stock"] == 2 and rows[new]["stock"] == 5
    other = login(client, "0500000006", role="partner")
    assert client.patch("/api/v1/partner/products/bulk", headers=other, json={"rows": [{"id": pid, "price": 1}]}).status_code == 404
    assert client.get(f"/api/v1/partner/products/{pid}", headers=other).status_code == 404
