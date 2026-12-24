"""Card / BNPL payments behind one interface, so the gateway can be chosen later.

Candidates (SAMA-licensed, support Apple Pay and mada): Moyasar, HyperPay, Tap. Tamara and Tabby have their own APIs.
Only the fake provider exists for now; it refuses to run outside dev/test.
The order is marked paid ONLY by a signed webhook from the gateway, never by the app.
"""
import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Protocol

from .config import get_settings
from .models import Order


@dataclass
class Checkout:
    provider: str
    reference: str
    redirect_url: str


@dataclass
class PaymentEvent:
    order_id: int
    reference: str
    status: str  # paid | failed | refunded
    amount: float


class PaymentProvider(Protocol):
    name: str

    def create_checkout(self, order: Order) -> Checkout: ...

    def parse_webhook(self, body: bytes, signature: str) -> PaymentEvent: ...


class FakeProvider:
    """Dev/test only. Webhooks are signed with HMAC-SHA256 over the raw body using the app secret."""
    name = "fake"

    def create_checkout(self, order: Order) -> Checkout:
        ref = f"fake_{order.id}"
        return Checkout(self.name, ref, f"https://example.invalid/pay/{ref}")

    @staticmethod
    def sign(body: bytes) -> str:
        return hmac.new(get_settings().secret_key.encode(), body, hashlib.sha256).hexdigest()

    def parse_webhook(self, body: bytes, signature: str) -> PaymentEvent:
        if not hmac.compare_digest(self.sign(body), signature or ""):
            raise PermissionError("bad signature")
        d = json.loads(body)
        return PaymentEvent(int(d["order_id"]), str(d["reference"]), str(d["status"]), float(d["amount"]))


def get_payments() -> PaymentProvider:
    s = get_settings()
    if s.payment_provider == "fake":
        if not s.is_dev:
            raise RuntimeError("fake payments are not allowed outside dev/test")
        return FakeProvider()
    raise NotImplementedError(f"payment provider '{s.payment_provider}' not wired yet")
