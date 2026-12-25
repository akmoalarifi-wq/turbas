# ترباس v2 — السيرفر

FastAPI + SQLAlchemy. PostgreSQL in production, SQLite for local dev and tests.
This folder lives on the `terbas-v2` branch and does not touch the current site on `main`.

## What changed from v1 (server.py)
- Login by SMS one-time code (6 digits, 5 min, 5 tries, rate-limited per phone and IP). No account is created without a verified code.
- Session tokens are random and stored only as a keyed hash; logout revokes them. Admin signs in by code too (no shared admin key, nothing in URLs).
- Every endpoint checks the caller's role and ownership (orders, chat, cars, points, partner prices/products).
- Customers never see a partner's name or phone; only its code, area, Google rating and in-app rating. The map location shows after the partner confirms.
- Chat masks phone numbers and links.
- Points: 10 SAR = 1 point, earned only when an order is delivered AND paid. Tiers by 12-month spend: normal, silver (3,000+, +10%), platinum (10,000+, +20%). Rewards are labor-only, priced per car brand, redeemable at any workshop; Terbas pays the workshop 50%. Points come back if the order is cancelled.
- Reviews on 3 axes after delivery and payment; a separate warranty review opens when the warranty ends.
- In-app account deletion (Apple requirement, PDPL).
- CORS allow-list, security headers, no API docs in production, secrets only from environment.

## Run locally
```bash
python -m venv venv && . venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m app.seed --demo --admin 05XXXXXXXX
uvicorn app.main:app --reload
# API docs: http://127.0.0.1:8000/docs   (codes print to the SMS outbox in dev only)
pytest -q
```

## Database and deploy
- Schema changes go through Alembic: `alembic revision --autogenerate -m "..."`, then `alembic upgrade head`.
- `Dockerfile` runs migrations, then the server, as a non-root user.
- `deploy/render.yaml` is a template for a new Render service with PostgreSQL. It is not active and nothing is deployed.

## Still to do before launch
- Pick the SMS provider (Unifonic / Taqnyat / Msegat) and wire it in `app/sms.py`.
- Payment gateway (Apple Pay, Tamara, Tabby) via a SAMA-licensed provider; webhooks set `payment_status`.
- A managed PostgreSQL with daily backups (and a run of the tests against it).
- Image upload for products, push notifications, delivery fees (25/35 SAR copied from v1, to confirm).


## Before launch: wallets and SAMA

Prepaid wallets (companies and individuals) hold customers' money that can only be spent on Terbas (closed loop,
no cash-out). Holding prepaid balances may need a review by SAMA (Saudi Central Bank) before launch, depending on the
amounts and how top-ups are collected. Get advice before turning wallets on in production. Top-up bonuses are paid
from Terbas's commission, never from the loyalty fund. SADAD bills need a payment provider that issues them; until then
top-ups are confirmed by hand in the admin panel after the money arrives.
