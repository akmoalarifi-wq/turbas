# ترباس v2 — السيرفر

FastAPI + SQLAlchemy. PostgreSQL in production, SQLite for local dev and tests.
This folder lives on the `terbas-v2` branch and does not touch the current site on `main`.

## What changed from v1 (server.py)
- Login by SMS one-time code (6 digits, 5 min, 5 tries, rate-limited per phone and IP). No account is created without a verified code.
- Session tokens are random and stored only as a keyed hash; logout revokes them. Admin signs in by code too (no shared admin key, nothing in URLs).
- Every endpoint checks the caller's role and ownership (orders, chat, cars, points, partner prices/products).
- Customers never see a partner's name or phone; only its code, area, Google rating and in-app rating. The map location shows after the partner confirms.
- Chat masks phone numbers and links.
- Points: 1 per SAR at workshops, 1 per 2.5 SAR at shops, earned only when an order is delivered AND paid; they expire two years after they were earned (cancelling a redemption doesn't renew them). Tiers by 12-month spend: normal, silver (3,000+, +10%), platinum (10,000+, +20%). Rewards are labor-only, priced per car brand, redeemable at any workshop; the shared loyalty fund pays the workshop 50%. Points come back if the order is cancelled.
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

The wallet (companies and individuals) can only be spent on orders at workshops and shops that have a direct agreement
with Terbas. Nothing is withdrawn as cash or sent to another account (decided Dec 31 2026). A refund goes back the way
the order was paid: wallet to wallet (cash part to cash, gift to gift), card to card through the payment company,
points to points, and cash paid at the workshop back in cash or by bank transfer, which the admin records under
"استرجاع كاش" (the partner owes it to Terbas). Someone closing their account with money in the wallet is sent to
support; ask the lawyer how to handle that case.

Why: under SAMA's Implementing Regulations for the Law of Payments and Payment Services (Articles 1, 7 and 49, as read
on Dec 31 2026), a balance that can't be redeemed in cash or transferred, and is spent only within a limited network of
partners with direct agreements, may count as a limited-network service. That needs registering with SAMA before it is
switched on, rather than an e-money licence. SAMA must be told when the value of transactions passes 5 million SAR in 12
months or 2 million SAR in one month. A lawyer has to confirm all of this before launch.

Top-ups are switched off in production until then (`topups_on`: off when `TERBAS_ENV=prod` unless
`TERBAS_TOPUPS_ENABLED=true`). The admin can turn them on or off on the stats tab, and should only turn them on after
the registration. Top-up bonuses are paid from Terbas's commission, never from the loyalty fund. SADAD bills need a
payment provider that issues them; until then top-ups are confirmed by hand in the admin panel after the money arrives.


## Rules that keep the money right (review of Dec 25 2026, tests in tests/test_review.py)

- Every change to an order locks its row first (`_load(..., change=True)`). Locks go order, user, company, product.
- An order is paid from the wallet it was made with (`order_wallet`), whatever company the person joins or leaves later.
- Every cancellation goes through `undo_order`: money, points and stock go back once.
- Commission follows the product sold (its kind and grade), not the kind of shop.
- Joining a company needs the person's yes when they already use Terbas; they can leave any time.
- A no-show can be recorded 24 hours after accepting (`TERBAS_NO_SHOW_WAIT_HOURS`) and never on an order with delivery or towing.
- In production set `TERBAS_CLIENT_IP_HEADER` or `TERBAS_TRUSTED_PROXIES`, or the server won't start: the per-address sign-in
  limit depends on it.


## Added by the second review (Dec 31 2026, tests in tests/test_security_round2.py)

- Cash the partner took for an order that is then refunded or cancelled is owed to Terbas from that moment, and waits under
  "استرجاع كاش" until the admin pays the customer. Recording cash never changes an order that was refunded or cancelled.
- The objection days count from the appointment if the job was marked delivered before it, and again from the moment late
  cash is recorded.
- With top-ups off nothing adds to a wallet: no request, no confirmation. A company payment only settles what a monthly
  company owes.
- "أصلي" exists only as a grade backed by a dealer invoice: other grades are a fixed list, the word is dropped from the name
  without an invoice, a part with an invoice can't be renamed, and an order never falls back to commercial silently.
- Uploaded pictures lose their location and device data (`prepare_image`). Requests over 3 MB are refused (`BodyLimit`).
- Checks that count rows and then add one take `one_at_a_time` first. Admin sign-ins last 12 hours.


## Before launch: contracts and money rules to check

- **Genuine parts terms and the 10,000 SAR penalty:** a lawyer should word the contract shops sign. A court can reduce a
  penalty it finds excessive, so the wording and amount need legal review. The app shows the terms and records when a shop
  accepts them; that click is not a substitute for a signed contract.
- **Objection window:** 3 days for workshop jobs, 7 days for unused parts (Saudi E-Commerce Law, Article 13, with its
  exceptions). Check the exceptions with a lawyer before launch.
- **Refund after an objection:** the invoice stays and is marked as refunded. Whether a credit note is needed, and on
  whose VAT number, is for the accountant.
- **Tow fee:** 120 SAR to the customer (up to 25 km), 100 to the driver, 20 to Terbas. It is not the workshop's sale and
  carries no workshop commission. How Terbas invoices its share is for the accountant.
