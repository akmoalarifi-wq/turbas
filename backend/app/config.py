"""Settings, read from environment variables prefixed TERBAS_."""
from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TERBAS_", env_file=".env", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"  # anything else doesn't start: a misspelled "production" would skip the checks below
    database_url: str = "sqlite:///./terbas-dev.db"
    secret_key: str = ""
    cors_origins: list[str] = []
    sms_provider: str = "console"  # console (dev only) | unifonic | taqnyat | msegat
    sms_token: str = ""  # provider API token, from the environment only
    sms_sender: str = ""  # registered sender name, e.g. Terbas
    payment_provider: str = "fake"  # fake (dev only) | moyasar | hyperpay | tap ...
    push_enabled: bool = False  # send real Expo pushes
    storage: str = "local"  # local (dev) | s3
    media_dir: str = "./media"
    s3_bucket: str = ""
    s3_endpoint: str = ""  # e.g. https://<account>.r2.cloudflarestorage.com ; empty for AWS
    s3_key_id: str = ""
    s3_secret: str = ""
    s3_public_base: str = ""  # public URL in front of the bucket

    otp_ttl_seconds: int = 300
    otp_max_attempts: int = 5
    otp_per_phone_per_hour: int = 5
    otp_per_ip_per_hour: int = 20
    otp_global_per_hour: int = 500  # caps SMS spend if someone rotates numbers and IPs
    # Where the caller's real address comes from, for the per-IP limit. Set ONE in production, after checking what the
    # host really sends: a header the host always overwrites (e.g. cf-connecting-ip), or how many proxies add to
    # X-Forwarded-For (the address is counted from the right, because callers can put anything on the left).
    client_ip_header: str = ""
    trusted_proxies: int = 0
    max_open_orders: int = 10
    # App Store / Play review: one customer phone that accepts a fixed code. Leave empty except during review.
    review_phone: str = ""
    review_code: str = ""
    session_ttl_days: int = 30
    admin_session_hours: int = 12  # the panel moves money, so its sign-in is short

    # default rates; the admin can change them (rate_settings table). Each order keeps the rates it was made with.
    commission_workshop: float = 0.15
    commission_parts_commercial: float = 0.10  # commercial / aftermarket spare parts
    commission_genuine: float = 0.06  # genuine (OEM) parts, tires, batteries, oils
    loyalty_shop: float = 0.02  # shops' share into the loyalty fund
    point_value_sar: float = 0.05  # each point is backed by this much in the loyalty fund (1 point per SAR at workshops)
    points_expire_days: int = 730  # points expire two years after they're earned
    # extra credit on a wallet top-up, paid from Terbas's commission (never the loyalty fund); admin may set 0-3%
    wallet_bonus: float = 0.01  # individuals: under the minimum or other methods
    wallet_bonus_company: float = 0.02  # companies: under the minimum or other methods
    wallet_bonus_transfer: float = 0.03  # bank transfer or SADAD (cheapest to receive), at or above the minimum
    topup_bonus_min: float = 500  # SAR; smaller transfers get the usual rate (each one is matched by hand)
    objection_days_workshop: int = 3  # the customer can object to a job this long after delivery
    objection_days_shop: int = 7  # an unused part: the e-commerce law's 7 days
    tow_fee: float = 120  # tow truck one way (to the workshop), what the customer pays (up to tow_max_km)
    tow_driver_share: float = 100  # of that, the tow driver's; the rest is Terbas's
    tow_fee_round: float = 240  # to the workshop and back
    tow_driver_share_round: float = 200
    # hydraulic (flat-bed that tilts) for low or sports cars, wheels that don't roll, accident damage
    tow_fee_hyd: float = 200
    tow_driver_share_hyd: float = 150
    tow_fee_hyd_round: float = 400
    tow_driver_share_hyd_round: float = 300
    tow_max_km: float = 25  # farther than this, the price is agreed separately
    topups_enabled: bool | None = None  # None: on everywhere but production (off there until registered with SAMA)
    fraud_penalty: float = 10_000  # per proven case of fake "genuine" parts, on top of refunding the customer
    redemption_platform_share: float = 0.5  # the loyalty fund pays the workshop 50% of a redeemed service's labor
    loyalty_rate_workshop: float = 0.05  # workshops' share into the shared loyalty fund
    no_show_limit: int = 3  # no-shows within no_show_window_days suspend ordering
    no_show_window_days: int = 90
    no_show_suspend_days: int = 14
    no_show_wait_hours: float = 24  # a no-show can only be called this long after accepting (and after the appointment)
    # delivery fees carried over from the old site's zones; to confirm with the owner
    delivery_fee_to_workshop: float = 25
    delivery_fee_to_customer: float = 35
    tier_silver_min: float = 3000
    tier_platinum_min: float = 10000
    tier_silver_bonus: float = 0.10
    tier_platinum_bonus: float = 0.20

    @model_validator(mode="after")
    def _check_prod(self):
        if self.env == "prod":
            problems = []
            if len(self.secret_key) < 32:
                problems.append("TERBAS_SECRET_KEY must be at least 32 chars")
            if self.sms_provider == "console":
                problems.append("TERBAS_SMS_PROVIDER cannot be console in prod")
            if self.payment_provider == "fake":
                problems.append("TERBAS_PAYMENT_PROVIDER cannot be fake in prod")
            if self.storage == "local":
                problems.append("TERBAS_STORAGE should be s3 in prod (local disk is wiped on redeploy)")
            if self.database_url.startswith("sqlite"):
                problems.append("use PostgreSQL in prod")
            if not self.client_ip_header and not self.trusted_proxies:
                problems.append("set TERBAS_CLIENT_IP_HEADER or TERBAS_TRUSTED_PROXIES, or everyone shares one sign-in limit")
            if not self.cors_origins:
                problems.append("TERBAS_CORS_ORIGINS must list allowed origins")
            if self.review_phone and len(self.review_code) != 6:
                problems.append("TERBAS_REVIEW_CODE must be 6 digits when TERBAS_REVIEW_PHONE is set")
            if problems:
                raise ValueError("; ".join(problems))
        elif not self.secret_key:
            self.secret_key = "dev-only-secret-not-for-production-use!!"
        return self

    @property
    def is_dev(self) -> bool:
        return self.env in ("dev", "test")


@lru_cache
def get_settings() -> Settings:
    return Settings()
