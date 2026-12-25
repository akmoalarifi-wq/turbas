FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
RUN useradd --create-home --uid 10001 terbas
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
USER terbas
# the caller's address is read in app/security.py (TERBAS_CLIENT_IP_HEADER or TERBAS_TRUSTED_PROXIES): trusting every
# X-Forwarded-For would let anyone type a new address per request and skip the sign-in limits
# migrations run before the server starts; never create tables from app code in prod
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-proxy-headers"]
