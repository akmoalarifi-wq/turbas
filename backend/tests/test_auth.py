from app.security import normalize_phone
from app.sms import ConsoleSms
from tests.conftest import last_code, login


def test_phone_formats():
    for raw in ("0551234567", "551234567", "+966551234567", "00966551234567", "٠٥٥١٢٣٤٥٦٧"):
        assert normalize_phone(raw) == "+966551234567"


def test_wrong_code_then_lockout(client):
    client.post("/api/v1/auth/otp/request", json={"phone": "0551112222"})
    good = last_code()
    bad = "000000" if good != "000000" else "111111"
    for _ in range(5):
        assert client.post("/api/v1/auth/otp/verify", json={"phone": "0551112222", "code": bad}).status_code == 400
    # 6th try is locked even with the right code
    assert client.post("/api/v1/auth/otp/verify", json={"phone": "0551112222", "code": good}).status_code == 429


def test_code_single_use(client):
    client.post("/api/v1/auth/otp/request", json={"phone": "0551112223"})
    code = last_code()
    assert client.post("/api/v1/auth/otp/verify", json={"phone": "0551112223", "code": code}).status_code == 200
    assert client.post("/api/v1/auth/otp/verify", json={"phone": "0551112223", "code": code}).status_code == 400


def test_rate_limit_per_phone(client):
    for _ in range(5):
        assert client.post("/api/v1/auth/otp/request", json={"phone": "0551112224"}).status_code == 200
    assert client.post("/api/v1/auth/otp/request", json={"phone": "0551112224"}).status_code == 429


def test_unknown_partner_gets_no_sms_and_same_answer(client):
    n = len(ConsoleSms.outbox)
    r = client.post("/api/v1/auth/otp/request", json={"phone": "0559999999", "role": "partner"})
    assert r.status_code == 200 and r.json()["sent"] is True
    assert len(ConsoleSms.outbox) == n


def test_protected_routes_need_token(client):
    for path in ("/api/v1/me", "/api/v1/orders", "/api/v1/partner/stats", "/api/v1/admin/stats"):
        assert client.get(path).status_code == 401


def test_customer_cannot_reach_admin_or_partner(client):
    h = login(client, "0551112225")
    assert client.get("/api/v1/admin/stats", headers=h).status_code == 403
    assert client.get("/api/v1/partner/stats", headers=h).status_code == 403


def test_logout_revokes(client):
    h = login(client, "0551112226")
    assert client.post("/api/v1/auth/logout", headers=h).status_code == 200
    assert client.get("/api/v1/me", headers=h).status_code == 401


def test_admin_login(client):
    h = login(client, "0555555555", role="admin")
    assert client.get("/api/v1/admin/stats", headers=h).status_code == 200


def test_admin_page_served_with_csp(client):
    r = client.get("/admin")
    assert r.status_code == 200 and "script-src 'self'" in r.headers["content-security-policy"]
    assert client.get("/admin/admin.js").status_code == 200
    assert client.get("/admin/../app/config.py").status_code == 404


def test_review_login_only_for_configured_phone(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "review_phone", "0500009999")
    monkeypatch.setattr(get_settings(), "review_code", "246810")
    n = len(ConsoleSms.outbox)
    assert client.post("/api/v1/auth/otp/request", json={"phone": "0500009999"}).status_code == 200
    assert len(ConsoleSms.outbox) == n  # no SMS for the review phone
    assert client.post("/api/v1/auth/otp/verify", json={"phone": "0500009999", "code": "000000"}).status_code == 400
    assert client.post("/api/v1/auth/otp/verify", json={"phone": "0500009999", "code": "246810"}).status_code == 200
    # the fixed code never works as partner/admin or for other numbers
    assert client.post("/api/v1/auth/otp/verify", json={"phone": "0500009999", "code": "246810", "role": "admin"}).status_code == 400
    assert client.post("/api/v1/auth/otp/verify", json={"phone": "0500009998", "code": "246810"}).status_code == 400


def test_taqnyat_request_shape(monkeypatch):
    import httpx
    from app.sms import TaqnyatSms
    seen = {}

    class R:
        status_code = 201

    def fake_post(url, **kw):
        seen.update(url=url, **kw)
        return R()

    monkeypatch.setattr(httpx, "post", fake_post)
    TaqnyatSms("tok", "Terbas").send("+966551234567", "hi")
    assert seen["url"] == "https://api.taqnyat.sa/v1/messages"
    assert seen["headers"]["Authorization"] == "Bearer tok"
    assert seen["json"] == {"recipients": ["966551234567"], "body": "hi", "sender": "Terbas"}


def test_public_site(client):
    r = client.get("/")
    assert r.status_code == 200 and "ترباس" in r.text and "script-src" not in r.headers["content-security-policy"]
    assert client.get("/site.css").status_code == 200
    assert client.get("/privacy").status_code == 200
