"""Invoices for completed orders, laid out as a Saudi simplified tax invoice.
Prices in Terbas are VAT-inclusive (what the customer sees is what they pay), so VAT is taken out of the total.
Phase 1 QR only; phase 2 (ZATCA API, signing) can use the frozen fields here later."""
import base64
import json
import uuid
from datetime import timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Invoice, Order, OrderAddon, Partner, Product, utcnow

VAT_RATE = 0.15


def zatca_qr(seller: str, vat_no: str, when_iso: str, total: float, vat: float) -> str:
    """ZATCA phase-1 QR: TLV of seller name, VAT number, timestamp, total with VAT, VAT amount, base64."""
    out = b""
    for tag, val in enumerate((seller, vat_no, when_iso, f"{total:.2f}", f"{vat:.2f}"), start=1):
        b = val.encode("utf-8")
        out += bytes([tag, len(b)]) + b
    return base64.b64encode(out).decode()


def _lines(db: Session, o: Order) -> list[dict]:
    addons = db.scalars(select(OrderAddon).where(OrderAddon.order_id == o.id, OrderAddon.status == "accepted")).all()
    labor_extra = sum(a.price for a in addons if a.kind == "labor")
    parts_extra = sum(a.price for a in addons if a.kind == "parts")
    lines = []
    if o.offer_id:
        lines.append({"title": f"أجرة يد: {o.title}", "qty": 1, "amount": round(o.labor_price - labor_extra, 2)})
    if o.product_id:
        pr = db.get(Product, o.product_id)
        unit = round((o.parts_price - parts_extra) / max(o.quantity, 1), 2)
        lines.append({"title": pr.name if pr else o.title, "qty": o.quantity, "amount": round(o.parts_price - parts_extra, 2),
                      "unit": unit})
    for a in addons:
        lines.append({"title": ("قطعة: " if a.kind == "parts" else "شغل إضافي: ") + a.title, "qty": 1, "amount": a.price})
    if o.delivery_fee:
        lines.append({"title": "توصيل", "qty": 1, "amount": o.delivery_fee})
    if o.tow_fee:
        lines.append({"title": ("سطحة هيدروليك" if o.tow_truck == "hydraulic" else "سطحة") +
                      (" روحة" if o.tow_trip == "one_way" else " روحة ورجعة"), "qty": 1, "amount": o.tow_fee})
    if o.points_discount:
        lines.append({"title": "خصم نقاط الولاء", "qty": 1, "amount": -o.points_discount})
    return lines


def issue_invoice(db: Session, o: Order) -> Invoice | None:
    """Create the invoice once the order is delivered and paid. Safe to call again."""
    inv = db.scalar(select(Invoice).where(Invoice.order_id == o.id))
    if inv or o.status != "delivered" or o.payment_status != "paid":
        return inv
    p = db.get(Partner, o.partner_id, with_for_update={"key_share": True})  # one number at a time per seller
    inv = db.scalar(select(Invoice).where(Invoice.order_id == o.id))
    if inv:  # the other side opened it a moment ago
        return inv
    seq = (db.scalar(select(func.count()).select_from(Invoice).where(Invoice.partner_id == p.id)) or 0) + 1
    taxed = bool(p.vat_number)
    total = round(o.total, 2)
    vat = round(total * VAT_RATE / (1 + VAT_RATE), 2) if taxed else 0.0
    now = utcnow()
    inv = Invoice(order_id=o.id, partner_id=p.id, number=f"{p.code}-{seq:06d}", uuid=str(uuid.uuid4()),
                  kind="simplified_tax" if taxed else "receipt", seller_name=p.legal_name, seller_vat=p.vat_number,
                  seller_cr=p.cr_number, lines_json=json.dumps(_lines(db, o), ensure_ascii=False),
                  total_excl_vat=round(total - vat, 2), vat_amount=vat, total=total, issued_at=now)
    if taxed:
        inv.qr_tlv = zatca_qr(p.legal_name, p.vat_number, now.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z"),
                              total, vat)
    db.add(inv)
    db.flush()
    return inv


def invoice_out(inv: Invoice, o: Order) -> dict:
    return {
        "number": inv.number, "uuid": inv.uuid, "kind": inv.kind,
        "title": "فاتورة ضريبية مبسطة" if inv.kind == "simplified_tax" else "إيصال",
        "seller_name": inv.seller_name, "seller_vat": inv.seller_vat, "seller_cr": inv.seller_cr,
        "issued_at": inv.issued_at.isoformat(), "order_id": o.id, "car": o.car_summary,
        "payment_method": o.payment_method, "lines": json.loads(inv.lines_json),
        # a refund after an objection: the invoice stays and is marked; a credit note still needs the accountant's check
        "refunded": o.status == "refunded",
        "total_excl_vat": inv.total_excl_vat, "vat_rate": VAT_RATE if inv.kind == "simplified_tax" else 0,
        "vat_amount": inv.vat_amount, "total": inv.total, "qr": inv.qr_tlv,
        "platform": "صادرة عبر منصة ترباس نيابة عن البائع",
    }
