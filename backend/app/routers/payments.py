import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Order, PushToken
from ..payments import get_payments
from ..security import Principal, current_principal, require_customer
from ..services import LOCK, award_points_if_due, take_points_back

router = APIRouter(tags=["payments"])


@router.post("/orders/{order_id}/pay")
def start_payment(order_id: int, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    o = db.get(Order, order_id, with_for_update=LOCK)
    if not o or o.user_id != p.id:
        raise HTTPException(404, "الطلب غير موجود")
    # wallet and company orders are already paid from the balance
    if o.payment_method in ("cash", "wallet", "company") or o.payment_status != "unpaid" or o.status in ("cancelled", "refunded") or \
            o.total <= 0:
        raise HTTPException(409, "هذا الطلب ما يحتاج دفع إلكتروني")
    co = get_payments().create_checkout(o)
    o.payment_reference = co.reference
    db.commit()
    return {"provider": co.provider, "redirect_url": co.redirect_url}


@router.post("/payments/webhook", include_in_schema=False)
async def payment_webhook(request: Request, db: Session = Depends(get_db)):
    body = await request.body()
    try:
        ev = get_payments().parse_webhook(body, request.headers.get("X-Signature", ""))
    except PermissionError:
        raise HTTPException(401, "bad signature")
    o = db.get(Order, ev.order_id, with_for_update=LOCK)
    if not o or o.payment_reference != ev.reference:
        raise HTTPException(404, "unknown payment")
    if ev.status == "paid" and o.payment_status == "unpaid":
        if round(ev.amount, 2) != round(o.total, 2):
            raise HTTPException(409, "amount mismatch")
        # money that lands after the order was cancelled is owed back
        o.payment_status = "refund_pending" if o.status in ("cancelled", "refunded") else "paid"
        award_points_if_due(db, o)
    elif ev.status == "refunded" and o.payment_status in ("paid", "refund_pending"):
        o.payment_status = "refunded"
        take_points_back(db, o)
    db.commit()
    return {"ok": True}


class PushTokenIn(BaseModel):
    token: str = Field(max_length=200)


@router.post("/push-token")
def register_push(body: PushTokenIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    if not re.fullmatch(r"Expo(nent)?PushToken\[[A-Za-z0-9_\-]+\]", body.token):
        raise HTTPException(422, "token")
    db.execute(delete(PushToken).where(PushToken.token == body.token))  # a device belongs to its latest sign-in
    db.add(PushToken(token=body.token, role=p.role, subject_id=p.id))
    db.commit()
    return {"ok": True}
