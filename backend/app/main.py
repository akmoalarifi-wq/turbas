"""Terbas v2 API."""
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import Base, get_engine
from .routers import admin, auth, catalog, me, orders, partner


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

    for r in (auth.router, catalog.router, me.router, orders.router, partner.router, admin.router):
        app.include_router(r, prefix="/api/v1")

    @app.get("/api/health")
    def health():
        return {"ok": True, "service": "terbas", "version": "2.0.0"}

    if s.is_dev:
        Base.metadata.create_all(get_engine())  # prod uses migrations
    return app


app = create_app()
