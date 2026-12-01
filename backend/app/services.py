import random
import re

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Category, Order, OrderItem, Product

ZONES = {
    "collection": ("Collect at the shop", 0),
    "kamangu": ("Kamangu, Gikambura and Kikuyu", 250),
    "kiambu": ("Rest of Kiambu", 400),
    "nairobi": ("Nairobi", 500),
    "other": ("Other parts of Kenya", 1200),
}

CONDITIONS = ("new", "used", "refurbished", "damaged")
AVAILABILITY = ("local", "on_order")
ORDER_STATUSES = (
    "placed",
    "processing",
    "ready",
    "out_for_delivery",
    "completed",
    "cancelled",
)


def normalize_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("254") and len(digits) == 12:
        local = digits
    elif digits.startswith("0") and len(digits) == 10:
        local = "254" + digits[1:]
    elif len(digits) == 9:
        local = "254" + digits
    else:
        raise HTTPException(
            status_code=400,
            detail="Enter a Kenyan mobile number, for example 0712 345 678",
        )
    if not local.startswith("2547") and not local.startswith("2541"):
        raise HTTPException(
            status_code=400,
            detail="Enter a Safaricom number starting with 07 or 01",
        )
    return local


def delivery_fee(zone: str, item_count: int) -> int:
    if zone not in ZONES:
        raise HTTPException(status_code=400, detail="Choose a delivery area")
    base = ZONES[zone][1]
    if zone == "collection" or item_count <= 1:
        return base
    return base + (100 * (item_count - 1))


def list_products(
    db: Session,
    *,
    q: str = "",
    category: str = "",
    condition: str = "",
    brand: str = "",
    availability: str = "",
    min_price: int | None = None,
    max_price: int | None = None,
    sort: str = "newest",
    page: int = 1,
    page_size: int | None = None,
) -> tuple[list[Product], int]:
    stmt = select(Product).where(Product.is_active == 1)
    if category:
        stmt = stmt.join(Category, Product.category_id == Category.id).where(Category.slug == category)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(Product.name.ilike(like), Product.brand.ilike(like), Product.summary.ilike(like))
        )
    if condition:
        if condition not in CONDITIONS:
            raise HTTPException(status_code=400, detail="Unknown condition")
        stmt = stmt.where(Product.condition == condition)
    if brand:
        stmt = stmt.where(Product.brand == brand)
    if availability:
        if availability not in AVAILABILITY:
            raise HTTPException(status_code=400, detail="Unknown availability")
        stmt = stmt.where(Product.availability == availability)
    if min_price is not None:
        stmt = stmt.where(Product.price_kes >= min_price)
    if max_price is not None:
        stmt = stmt.where(Product.price_kes <= max_price)
    if sort == "price_asc":
        stmt = stmt.order_by(Product.price_kes.asc(), Product.id.desc())
    elif sort == "price_desc":
        stmt = stmt.order_by(Product.price_kes.desc(), Product.id.desc())
    else:
        stmt = stmt.order_by(Product.id.desc())
    rows = list(db.scalars(stmt).unique().all())
    total = len(rows)
    if page_size is not None:
        size = max(1, min(int(page_size), 48))
        current = max(1, int(page))
        start = (current - 1) * size
        rows = rows[start : start + size]
    return rows, total


def brands(db: Session) -> list[str]:
    rows = db.scalars(select(Product.brand).where(Product.is_active == 1).distinct().order_by(Product.brand)).all()
    return list(rows)


def category_map(db: Session) -> dict[int, Category]:
    rows = db.scalars(select(Category)).all()
    return {row.id: row for row in rows}


def product_by_slug(db: Session, slug: str) -> Product:
    product = db.scalar(select(Product).where(Product.slug == slug, Product.is_active == 1))
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


def public_product(product: Product, category: Category | None) -> dict:
    return {
        "id": product.id,
        "name": product.name,
        "slug": product.slug,
        "brand": product.brand,
        "summary": product.summary,
        "description": product.description,
        "price_kes": product.price_kes,
        "condition": product.condition,
        "country_of_origin": product.country_of_origin,
        "availability": product.availability,
        "warranty": product.warranty,
        "returns_note": product.returns_note,
        "accessories": product.accessories,
        "known_defects": product.known_defects,
        "test_status": product.test_status,
        "stock": product.stock,
        "image": product.image,
        "featured": bool(product.featured),
        "category": None
        if category is None
        else {"name": category.name, "slug": category.slug},
    }


def _new_order_number(db: Session) -> str:
    for _ in range(8):
        number = f"JT-{random.randint(100000, 999999)}"
        exists = db.scalar(select(Order.id).where(Order.number == number))
        if exists is None:
            return number
    raise HTTPException(status_code=500, detail="Could not allocate an order number")


def place_order(db: Session, payload: dict, user_id: int | None) -> Order:
    items = payload["items"]
    slugs = [item["slug"] for item in items]
    if len(slugs) != len(set(slugs)):
        raise HTTPException(status_code=400, detail="Each product should appear once")
    products = list(
        db.scalars(select(Product).where(Product.slug.in_(slugs), Product.is_active == 1).with_for_update()).all()
    )
    by_slug = {product.slug: product for product in products}
    missing = [slug for slug in slugs if slug not in by_slug]
    if missing:
        raise HTTPException(status_code=400, detail="A product in the cart is no longer available")

    fulfillment = payload["fulfillment"]
    zone = "collection" if fulfillment == "collection" else payload["zone"]
    if fulfillment == "delivery" and zone == "collection":
        raise HTTPException(status_code=400, detail="Choose a delivery area")
    if fulfillment == "delivery" and not payload["address"].strip():
        raise HTTPException(status_code=400, detail="Enter a delivery address")

    lines: list[tuple[Product, int]] = []
    for item in items:
        product = by_slug[item["slug"]]
        qty = item["qty"]
        if qty < 1 or qty > 10:
            raise HTTPException(status_code=400, detail="Quantity must be between 1 and 10")
        if product.availability == "local" and qty > product.stock:
            raise HTTPException(
                status_code=400,
                detail=f"Only {product.stock} of {product.name} left in the shop",
            )
        if product.availability == "on_order" and product.stock and qty > product.stock:
            raise HTTPException(
                status_code=400,
                detail=f"Only {product.stock} of {product.name} can be ordered just now",
            )
        lines.append((product, qty))

    item_count = sum(qty for _, qty in lines)
    fee = delivery_fee(zone, item_count)
    subtotal = sum(product.price_kes * qty for product, qty in lines)
    phone = normalize_phone(payload["phone"])
    mpesa_phone = normalize_phone(payload.get("mpesa_phone") or payload["phone"])
    try:
        return _save_order(
            db, payload, user_id, lines, fulfillment, zone, fee, subtotal, phone, mpesa_phone
        )
    except HTTPException:
        db.rollback()
        raise


def _save_order(db, payload, user_id, lines, fulfillment, zone, fee, subtotal, phone, mpesa_phone) -> Order:
    order = Order(
        number=_new_order_number(db),
        user_id=user_id,
        customer_name=payload["customer_name"].strip(),
        email=(payload.get("email") or "").strip().lower(),
        phone=phone,
        fulfillment=fulfillment,
        zone=zone,
        address=payload.get("address", "").strip(),
        notes=payload.get("notes", "").strip(),
        subtotal=subtotal,
        delivery_fee=fee,
        total=subtotal + fee,
        payment_method="mpesa",
        mpesa_phone=mpesa_phone,
        payment_status="awaiting",
        status="placed",
    )
    db.add(order)
    db.flush()
    for product, qty in lines:
        db.add(
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                name=product.name,
                slug=product.slug,
                condition=product.condition,
                unit_price=product.price_kes,
                qty=qty,
            )
        )
        if product.stock:
            product.stock -= qty
    db.commit()
    db.refresh(order)
    return order


def restore_stock(db: Session, order: Order) -> None:
    items = db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)).all()
    for item in items:
        if item.product_id is None:
            continue
        product = db.get(Product, item.product_id)
        if product is not None:
            product.stock += item.qty


def order_dict(db: Session, order: Order) -> dict:
    items = db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)).all()
    return {
        "number": order.number,
        "customer_name": order.customer_name,
        "email": order.email,
        "phone": order.phone,
        "fulfillment": order.fulfillment,
        "zone": order.zone,
        "zone_label": ZONES.get(order.zone, (order.zone, 0))[0],
        "address": order.address,
        "notes": order.notes,
        "subtotal": order.subtotal,
        "delivery_fee": order.delivery_fee,
        "total": order.total,
        "payment_method": order.payment_method,
        "mpesa_phone": order.mpesa_phone,
        "payment_status": order.payment_status,
        "status": order.status,
        "created_at": order.created_at.isoformat(timespec="minutes"),
        "items": [
            {
                "name": item.name,
                "slug": item.slug,
                "condition": item.condition,
                "unit_price": item.unit_price,
                "qty": item.qty,
            }
            for item in items
        ],
    }
