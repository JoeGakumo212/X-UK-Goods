from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_optional_user
from app.models import Order, User
from app.services import normalize_phone, order_dict, place_order

router = APIRouter(prefix="/api/orders", tags=["orders"])


class ItemIn(BaseModel):
    slug: str = Field(min_length=1, max_length=160)
    qty: int = Field(ge=1, le=10)


class OrderIn(BaseModel):
    customer_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=9, max_length=20)
    email: str = ""
    fulfillment: str = Field(pattern="^(delivery|collection)$")
    zone: str = "collection"
    address: str = ""
    notes: str = ""
    mpesa_phone: str = ""
    items: list[ItemIn] = Field(min_length=1, max_length=30)


@router.post("")
def create_order(
    payload: OrderIn,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> dict:
    if payload.email.strip() and "@" not in payload.email:
        raise HTTPException(status_code=400, detail="Enter a valid email or leave it blank")
    order = place_order(
        db,
        {
            "customer_name": payload.customer_name,
            "phone": payload.phone,
            "email": payload.email,
            "fulfillment": payload.fulfillment,
            "zone": payload.zone,
            "address": payload.address,
            "notes": payload.notes,
            "mpesa_phone": payload.mpesa_phone,
            "items": [item.model_dump() for item in payload.items],
        },
        user.id if user else None,
    )
    body = order_dict(db, order)
    body["message"] = (
        "Order placed. Pay from the Safaricom number you entered. "
        "We confirm the M-Pesa payment before the goods are released. "
        "Keep this order number to track it. There is no till number on this page."
    )
    return body


@router.get("/track")
def track(number: str, phone: str, db: Session = Depends(get_db)) -> dict:
    order = db.scalar(select(Order).where(Order.number == number.strip().upper()))
    if order is None or order.phone != normalize_phone(phone):
        raise HTTPException(status_code=404, detail="No order matches that number and phone")
    return order_dict(db, order)


@router.get("/mine")
def mine(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    orders = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.id.desc())).all()
    return [order_dict(db, order) for order in orders]
