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


def get_sms() -> SmsProvider:
    s = get_settings()
    if s.sms_provider == "console":
        if not s.is_dev:
            raise RuntimeError("console SMS is not allowed outside dev/test")
        return ConsoleSms()
    raise NotImplementedError(f"SMS provider '{s.sms_provider}' not wired yet")
