"""Terbas v2 API."""
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import Base, get_engine
from .routers import admin, auth, catalog, company, me, orders, partner, payments, support


MAX_BODY = 3 * 1024 * 1024  # a 2 MB photo and its form


class BodyLimit:
    """Refuses a request bigger than anything the apps send, before it's read into memory: without it anyone, signed in or
    not, could fill the server's memory with one request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        size = dict(scope["headers"]).get(b"content-length", b"")
        if size.isdigit() and int(size) > MAX_BODY:
            return await self._refuse(scope, receive, send)
        parts, total = [], 0
        while True:  # counted too: a request can leave its size out
            m = await receive()
            if m["type"] != "http.request":
                return
            total += len(m.get("body", b""))
            if total > MAX_BODY:
                return await self._refuse(scope, receive, send)
            parts.append(m.get("body", b""))
            if not m.get("more_body"):
                break
        body, given = b"".join(parts), False

        async def replay():
            nonlocal given
            if given:
                return await receive()
            given = True
            return {"type": "http.request", "body": body, "more_body": False}
        await self.app(scope, replay, send)

    @staticmethod
    async def _refuse(scope, receive, send):
        await JSONResponse({"detail": "الملف كبير، الحد 2 ميجا"}, status_code=413)(scope, receive, send)


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Terbas API", version="2.0.0",
                  docs_url="/docs" if s.is_dev else None, redoc_url=None, openapi_url="/openapi.json" if s.is_dev else None)

    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=False,
                           allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                           allow_headers=["Authorization", "Content-Type"])

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store"
        if not s.is_dev:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return resp

    app.add_middleware(BodyLimit)

    @app.exception_handler(RequestValidationError)
    async def bad_input(request: Request, e: RequestValidationError):
        # without repeating what was sent: a NaN in it can't be written as JSON and turned a refusal into a server error
        return JSONResponse({"detail": [{"loc": list(x["loc"]), "msg": x["msg"], "type": x["type"]} for x in e.errors()]}, status_code=422)

    for r in (auth.router, catalog.router, me.router, orders.router, partner.router, admin.router, payments.router, support.router, company.router):
        app.include_router(r, prefix="/api/v1")

    static = Path(__file__).parent / "static"
    admin_files = {"": "admin.html", "admin.js": "admin.js", "admin.css": "admin.css"}

    @app.get("/admin", include_in_schema=False)
    @app.get("/admin/{name}", include_in_schema=False)
    def admin_page(name: str = ""):
        if name not in admin_files:
            raise HTTPException(404)
        resp = FileResponse(static / admin_files[name])
        resp.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' https:; "
            "form-action 'none'; frame-ancestors 'none'; base-uri 'none'")
        return resp

    if s.storage == "local":
        import re as _re

        @app.get("/media/{key}", include_in_schema=False)
        def media(key: str):
            if not _re.fullmatch(r"[0-9a-f]{32}\.(jpg|png|webp)", key):
                raise HTTPException(404)
            path = Path(s.media_dir) / key
            if not path.is_file():
                raise HTTPException(404)
            resp = FileResponse(path)
            resp.headers["Content-Security-Policy"] = "default-src 'none'"
            return resp

    site_csp = "default-src 'none'; style-src 'self'; img-src 'self' https:; frame-ancestors 'none'; base-uri 'none'"

    @app.get("/", include_in_schema=False)
    def home_page():
        resp = FileResponse(static / "site" / "index.html")
        resp.headers["Content-Security-Policy"] = site_csp
        resp.headers["Cache-Control"] = "public, max-age=300"
        return resp

    @app.get("/site.css", include_in_schema=False)
    def site_css():
        return FileResponse(static / "site" / "site.css", media_type="text/css")

    @app.get("/privacy", include_in_schema=False)
    def privacy():
        resp = FileResponse(static / "privacy.html")
        resp.headers["Content-Security-Policy"] = site_csp
        return resp

    @app.get("/api/health")
    def health():
        return {"ok": True, "service": "terbas", "version": "2.0.0"}

    if s.is_dev:
        Base.metadata.create_all(get_engine())  # prod uses migrations
    return app


app = create_app()
