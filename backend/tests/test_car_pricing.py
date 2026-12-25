from tests.conftest import login


def _brand(c, en):
    return next(b for b in c.get("/api/v1/vehicles/brands").json() if b["name_en"] == en)


def _add_car(c, h, brand_en, model_en, year=2020):
    b = _brand(c, brand_en)
    m = next(x for x in c.get("/api/v1/vehicles/models", params={"brand_id": b["id"]}).json() if x["name_en"] == model_en)
    return c.post("/api/v1/me/cars", headers=h, json={"brand_id": b["id"], "model_id": m["id"], "year": year, "cylinders": 4,
                                                       "fuel": "petrol"}).json(), m


def test_price_per_group_make_and_model(client):
    ws = login(client, "0500000001", role="partner")
    roots = client.get("/api/v1/categories").json()
    brakes = next(r["id"] for r in roots if r["slug"] == "brakes")
    board = client.get("/api/v1/partner/price-board", headers=ws, params={"category_id": brakes}).json()
    pads = next(r for r in board if r["name"] == "تغيير فحمات أمامية")
    sid = pads["service_def_id"]
    assert pads["price"] == 150 and pads["general_price"] == 150
    # German cars cost more, and one model needs programming
    r = client.post("/api/v1/partner/offers/bulk", headers=ws, json={"group": "european", "rows": [{"service_def_id": sid, "price": 300}]})
    assert r.status_code == 200 and r.json()["saved"] == 1
    eu = client.get("/api/v1/partner/price-board", headers=ws, params={"category_id": brakes, "group": "european"}).json()
    assert next(x for x in eu if x["service_def_id"] == sid)["price"] == 300
    bmw = _brand(client, "BMW")
    x5 = next(m for m in client.get("/api/v1/vehicles/models", params={"brand_id": bmw["id"]}).json() if m["name_en"] == "X5")
    client.post("/api/v1/partner/offers/bulk", headers=ws, json={"model_id": x5["id"], "rows": [{"service_def_id": sid, "price": 450}]})
    assert client.post("/api/v1/partner/offers/bulk", headers=ws,
                       json={"group": "asian", "model_id": x5["id"], "rows": []}).status_code == 422

    cust = login(client, "0551238001")
    camry, _ = _add_car(client, cust, "Toyota", "Camry")
    x5car, _ = _add_car(client, cust, "BMW", "X5")
    s3, _ = _add_car(client, cust, "BMW", "3 Series")
    price = lambda car: next(o for o in client.get("/api/v1/offers/for-my-car", headers=cust, params={"car_id": car["id"], "service_def_id": sid}).json()
                             if o["provider"]["code"] == "WR-1001")
    assert price(camry)["price"] == 150 and price(s3)["price"] == 300 and price(x5car)["price"] == 450
    # without a car the list says "from" the lowest price
    gen = next(o for o in client.get("/api/v1/offers", params={"service_def_id": sid}).json() if o["provider"]["code"] == "WR-1001")
    assert gen["price_from"] is True and gen["price"] == 150
    # ordering from the general row still charges this car's price
    o = client.post("/api/v1/orders", headers=cust, json={"offer_id": gen["id"], "car_id": x5car["id"]}).json()
    assert o["labor_price"] == 450 and o["total"] == 450
    # removing the European price falls back to the all-cars price
    client.post("/api/v1/partner/offers/bulk", headers=ws, json={"group": "european", "rows": [{"service_def_id": sid, "price": None}]})
    assert price(s3)["price"] == 150


def test_my_cars_default(client):
    cust = login(client, "0551238002")
    a, _ = _add_car(client, cust, "Toyota", "Camry")
    b, _ = _add_car(client, cust, "Hyundai", "Elantra")
    cars = client.get("/api/v1/me/cars", headers=cust).json()
    assert cars[0]["id"] == a["id"] and cars[0]["is_default"] and "كامري" in cars[0]["label"]
    assert client.post(f"/api/v1/me/cars/{b['id']}/default", headers=cust).status_code == 200
    cars = client.get("/api/v1/me/cars", headers=cust).json()
    assert cars[0]["id"] == b["id"] and not cars[1]["is_default"]
    client.delete(f"/api/v1/me/cars/{b['id']}", headers=cust)
    assert client.get("/api/v1/me/cars", headers=cust).json()[0]["is_default"] is True
    other = login(client, "0551238003")
    assert client.post(f"/api/v1/me/cars/{a['id']}/default", headers=other).status_code == 404
