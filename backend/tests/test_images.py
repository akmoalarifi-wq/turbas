from tests.conftest import login

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_product_image_upload(client):
    shop = login(client, "0500000010", role="partner")
    pid = client.get("/api/v1/partner/products", headers=shop).json()[0]["id"]
    r = client.post(f"/api/v1/partner/products/{pid}/image", headers=shop, files={"file": ("a.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    url = r.json()["image_url"]
    assert client.get(url).status_code == 200
    assert client.get("/api/v1/products", params={"kind": "tires"}).json()[0]["image_url"] == url
    # html pretending to be an image is refused
    bad = client.post(f"/api/v1/partner/products/{pid}/image", headers=shop,
                      files={"file": ("x.png", b"<script>alert(1)</script>", "image/png")})
    assert bad.status_code == 415
    other = login(client, "0500000006", role="partner")
    assert client.post(f"/api/v1/partner/products/{pid}/image", headers=other,
                       files={"file": ("a.png", PNG, "image/png")}).status_code == 404
    assert client.get("/media/../app/config.py").status_code == 404


def test_s3_storage_put(monkeypatch):
    import boto3
    from app.storage import S3Storage
    calls = {}

    class C:
        def put_object(self, **kw):
            calls.update(kw)

    monkeypatch.setattr(boto3, "client", lambda *a, **k: C())
    st = S3Storage("bkt", "https://r2.example", "id", "sec", "https://img.terbas.sa/")
    key = st.put(PNG, "png")
    assert calls["Bucket"] == "bkt" and calls["ContentType"] == "image/png" and calls["Key"] == key
    assert st.url(key) == "https://img.terbas.sa/" + key
