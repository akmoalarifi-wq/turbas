"""SMS sending behind one interface, so the provider can be chosen later.

Saudi senders need a registered Sender ID (CST/CITC). Candidates: Unifonic, Taqnyat, Msegat.
Only the console provider exists for now, and it refuses to run in production.
"""
import logging
from typing import Protocol

from .config import get_settings

log = logging.getLogger("terbas.sms")


class SmsProvider(Protocol):
    def send(self, phone: str, text: str) -> None: ...


class ConsoleSms:
    """Dev/test only: keeps the last message in memory and logs that one was sent (never the code)."""
    outbox: list[tuple[str, str]] = []

    def send(self, phone: str, text: str) -> None:
        ConsoleSms.outbox.append((phone, text))
        log.info("SMS queued to %s***", phone[:7])


class TaqnyatSms:
    """https://dev.taqnyat.sa/en/doc/sms — POST /v1/messages, Bearer token, 201 on success."""
    URL = "https://api.taqnyat.sa/v1/messages"

    def __init__(self, token: str, sender: str):
        if not token or not sender:
            raise RuntimeError("TERBAS_SMS_TOKEN and TERBAS_SMS_SENDER are required for Taqnyat")
        self.token, self.sender = token, sender

    def send(self, phone: str, text: str) -> None:
        import httpx
        r = httpx.post(self.URL, timeout=10,
                       headers={"Authorization": f"Bearer {self.token}"},
                       json={"recipients": [phone.lstrip("+")], "body": text, "sender": self.sender})
        if r.status_code != 201:
            log.error("Taqnyat SMS failed: HTTP %s", r.status_code)  # never log the body: it holds the code
            raise RuntimeError("sms_failed")


def get_sms() -> SmsProvider:
    s = get_settings()
    if s.sms_provider == "console":
        if not s.is_dev:
            raise RuntimeError("console SMS is not allowed outside dev/test")
        return ConsoleSms()
    if s.sms_provider == "taqnyat":
        return TaqnyatSms(s.sms_token, s.sms_sender)
    raise NotImplementedError(f"SMS provider '{s.sms_provider}' not wired yet")
