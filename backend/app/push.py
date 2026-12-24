"""Push notifications through Expo's push service. Failures never break the request that triggered them."""
import logging

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import PushToken

log = logging.getLogger("terbas.push")
EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
sent: list[dict] = []  # dev/test record


def tokens_for(db: Session, role: str, subject_id: int) -> list[str]:
    return list(db.scalars(select(PushToken.token).where(PushToken.role == role, PushToken.subject_id == subject_id)))


def send(tokens: list[str], title: str, body: str, data: dict | None = None) -> None:
    if not tokens:
        return
    msgs = [{"to": t, "title": title, "body": body, "data": data or {}, "sound": "default"} for t in tokens]
    if not get_settings().push_enabled:
        sent.extend(msgs)
        return
    try:
        httpx.post(EXPO_PUSH_URL, json=msgs, timeout=10)
    except Exception as e:  # noqa: BLE001
        log.warning("push failed: %s", e)
