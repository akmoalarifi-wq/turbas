"""ترباس للشركات: the fleet manager's dashboard, people, budget and approvals."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Car, Company, Order, User, utcnow
from ..security import Principal, normalize_phone, require_customer
from ..services import company_spend, maintenance_summary, mask_contacts, wallet_balance

router = APIRouter(prefix="/company", tags=["company"])


def _member(db: Session, p: Principal) -> tuple[User, Company]:
    u = db.get(User, p.id)
    if not u.company_id:
        raise HTTPException(404, "حسابك مو مربوط بشركة")
    return u, db.get(Company, u.company_id)


def _manager(db: Session, p: Principal) -> tuple[User, Company]:
    u, c = _member(db, p)
    if u.company_role != "manager":
        raise HTTPException(403, "هذي لمسؤول الشركة")
    return u, c


@router.get("")
def dashboard(p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    u, c = _member(db, p)
    now = utcnow()
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    year = month.replace(month=1)
    cars = db.scalars(select(Car).where(Car.company_id == c.id)).all()
    pending = db.scalars(select(Order).where(Order.company_id == c.id, Order.approval == "pending",
                                            Order.status == "pending_confirm")
                         .order_by(Order.id.desc())).all()
    members = db.scalars(select(User).where(User.company_id == c.id, User.deleted_at.is_(None))).all()
    return {
        "company": {"id": c.id, "name": c.name, "billing": c.billing, "approval_limit": c.approval_limit,
                    "monthly_budget": c.monthly_budget, "annual_budget": c.annual_budget, "auto_assign": c.auto_assign,
                    "credit_limit": c.credit_limit},
        "me": {"role": u.company_role},
        "spend": {"month": company_spend(db, c.id, month), "year": company_spend(db, c.id, year)},
        "wallet": wallet_balance(db, "company", c.id),
        "maintenance": maintenance_summary(db, cars),
        "pending_approvals": [{"order_id": o.id, "title": o.title, "total": o.total, "car": o.car_summary,
                               "by": (db.get(User, o.user_id).name or "موظف"), "at": o.created_at.isoformat()}
                              for o in pending],
        "invites": [{"id": m.id, "phone": m.phone, "role": m.company_invite_role} for m in db.scalars(
            select(User).where(User.company_invite_id == c.id, User.deleted_at.is_(None)))] if u.company_role == "manager" else [],
        "members": [{"id": m.id, "name": m.name, "phone": m.phone, "role": m.company_role} for m in members],
    }


class SettingsIn(BaseModel):
    approval_limit: float | None = Field(default=None, ge=0, le=1_000_000)
    monthly_budget: float | None = Field(default=None, ge=0, le=100_000_000)
    annual_budget: float | None = Field(default=None, ge=0, le=1_000_000_000)
    auto_assign: bool | None = None


@router.patch("")
def update_settings(body: SettingsIn, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    _, c = _manager(db, p)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(c, k, v)
    db.commit()
    return {"ok": True}


class MemberIn(BaseModel):
    phone: str = Field(max_length=20)
    name: str = Field(default="", max_length=80)
    role: str = Field(default="member", pattern="^(member|manager)$")


@router.post("/members", status_code=201)
def add_member(body: MemberIn, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    """The manager adds a driver or employee by phone. A new number joins when it first signs in; someone who already
    uses Terbas gets a request and joins only if they accept, because joining swaps their cars and wallet for the company's."""
    me, c = _manager(db, p)
    try:
        phone = normalize_phone(body.phone)
    except ValueError as e:
        raise HTTPException(422, str(e))
    u = db.scalar(select(User).where(User.phone == phone))
    if u and u.company_id and u.company_id != c.id:
        raise HTTPException(409, "هالرقم مربوط بشركة ثانية")
    if u and u.id == me.id:
        raise HTTPException(409, "ما تقدر تغير صلاحيتك بنفسك")
    if u and not u.company_id:
        u.company_invite_id, u.company_invite_role = c.id, body.role
        db.commit()
        return {"id": u.id, "invited": True}
    name = mask_contacts(body.name.strip(), 80)
    if not u:
        u = User(phone=phone, name=name)
        db.add(u)
    u.company_id, u.company_role = c.id, body.role
    if name and not u.name:
        u.name = name
    db.commit()
    return {"id": u.id, "invited": False}


@router.delete("/members/{user_id}")
def remove_member(user_id: int, p: Principal = Depends(require_customer), db: Session = Depends(get_db)):
    me, c = _manager(db, p)
    u = db.get(User, user_id)
    if u and u.company_invite_id == c.id:  # take back a request they haven't answered
        u.company_invite_id, u.company_invite_role = None, ""
        db.commit()
        return {"ok": True}
    if not u or u.company_id != c.id:
        raise HTTPException(404, "غير موجود")
    if u.id == me.id:
        raise HTTPException(409, "ما تقدر تشيل نفسك")
    u.company_id, u.company_role = None, ""
    db.commit()
    return {"ok": True}
