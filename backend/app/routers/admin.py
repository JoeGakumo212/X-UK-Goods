import re
from io import BytesIO

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from openpyxl import Workbook, load_workbook
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_admin, get_catalogue, get_staff
from app.models import Category, Order, Product, User
from app.security import hash_password
from app.services import (
    AVAILABILITY,
    CONDITIONS,
    ORDER_STATUSES,
    category_map,
    normalize_phone,
    order_dict,
    public_product,
    restore_stock,
)

PLACEHOLDER_IMAGE = "/static/products/placeholder.svg"
MAX_IMPORT_ROWS = 500
MAX_IMPORT_BYTES = 2_000_000
IMPORT_REQUIRED = (
    "name",
    "brand",
    "category",
    "price_kes",
    "condition",
    "availability",
    "stock",
    "summary",
)
IMPORT_OPTIONAL = ("warranty", "accessories", "known_defects", "test_status")
STAFF_ROLES = ("cashier", "manager", "admin")

router = APIRouter(prefix="/api/admin", tags=["admin"])


class ProductIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=2, max_length=160)
    brand: str = Field(min_length=1, max_length=80)
    category_slug: str
    summary: str = Field(min_length=2, max_length=280)
    description: str = Field(min_length=2, max_length=4000)
    price_kes: int = Field(ge=1, le=10_000_000)
    condition: str
    availability: str
    warranty: str = Field(max_length=240)
    returns_note: str = Field(max_length=240)
    accessories: str = ""
    known_defects: str = ""
    test_status: str = Field(max_length=240)
    stock: int = Field(ge=0, le=100000)
    image: str = ""
    featured: bool = False
    is_active: bool = True


class ProductPatch(BaseModel):
    name: str | None = None
    brand: str | None = None
    category_slug: str | None = None
    summary: str | None = None
    description: str | None = None
    price_kes: int | None = Field(default=None, ge=1, le=10_000_000)
    condition: str | None = None
    availability: str | None = None
    warranty: str | None = None
    returns_note: str | None = None
    accessories: str | None = None
    known_defects: str | None = None
    test_status: str | None = None
    stock: int | None = Field(default=None, ge=0, le=100000)
    image: str | None = None
    featured: bool | None = None
    is_active: bool | None = None


class OrderPatch(BaseModel):
    status: str | None = None
    payment_status: str | None = None


class StaffIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=180)
    phone: str = Field(min_length=9, max_length=20)
    role: str
    password: str = Field(min_length=8, max_length=80)


def _category(db: Session, slug: str) -> Category:
    row = db.scalar(select(Category).where(Category.slug == slug))
    if row is None:
        raise HTTPException(status_code=400, detail="Unknown category")
    return row


def _check_enums(condition: str | None, availability: str | None) -> None:
    if condition is not None and condition not in CONDITIONS:
        raise HTTPException(status_code=400, detail="Condition must be new, used, refurbished or damaged")
    if availability is not None and availability not in AVAILABILITY:
        raise HTTPException(status_code=400, detail="Availability must be local or on_order")


@router.get("/summary")
def summary(user: User = Depends(get_staff), db: Session = Depends(get_db)) -> dict:
    orders = db.scalars(select(Order)).all()
    by_status: dict[str, int] = {}
    for order in orders:
        by_status[order.status] = by_status.get(order.status, 0) + 1
    received = [order for order in orders if order.payment_status == "received" and order.status != "cancelled"]
    awaiting = [order for order in orders if order.payment_status == "awaiting" and order.status != "cancelled"]
    registered = db.scalar(select(func.count()).select_from(User).where(User.role == "customer")) or 0
    guest_phones = {order.phone for order in orders if order.user_id is None}
    low_stock = db.scalar(
        select(func.count()).select_from(Product).where(Product.is_active == 1, Product.stock <= 2)
    ) or 0
    recent = sorted(orders, key=lambda order: order.id, reverse=True)[:6]
    return {
        "role": user.role,
        "orders": len(orders),
        "customers": registered + len(guest_phones),
        "products": db.scalar(select(func.count()).select_from(Product)) or 0,
        "revenue_kes": sum(order.total for order in received),
        "awaiting_kes": sum(order.total for order in awaiting),
        "awaiting_orders": len(awaiting),
        "low_stock": low_stock,
        "by_status": by_status,
        "recent": [
            {
                "number": order.number,
                "customer_name": order.customer_name,
                "total": order.total,
                "status": order.status,
                "payment_status": order.payment_status,
            }
            for order in recent
        ],
    }


@router.get("/orders")
def orders(_: User = Depends(get_staff), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Order).order_by(Order.id.desc())).all()
    return [order_dict(db, order) for order in rows]


@router.patch("/orders/{number}")
def update_order(
    number: str,
    payload: OrderPatch,
    _: User = Depends(get_staff),
    db: Session = Depends(get_db),
) -> dict:
    order = db.scalar(select(Order).where(Order.number == number.strip().upper()))
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if payload.payment_status is not None:
        if payload.payment_status not in ("awaiting", "received"):
            raise HTTPException(status_code=400, detail="Payment status must be awaiting or received")
        order.payment_status = payload.payment_status
        if payload.payment_status == "received" and order.status == "placed":
            order.status = "processing"
    if payload.status is not None:
        if payload.status not in ORDER_STATUSES:
            raise HTTPException(status_code=400, detail="Unknown order status")
        if order.status == "cancelled" and payload.status != "cancelled":
            raise HTTPException(status_code=400, detail="A cancelled order stays cancelled")
        if payload.status == "cancelled" and order.status != "cancelled":
            restore_stock(db, order)
        order.status = payload.status
    db.commit()
    db.refresh(order)
    return order_dict(db, order)


@router.get("/products")
def products(_: User = Depends(get_catalogue), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Product).order_by(Product.id.desc())).all()
    cats = category_map(db)
    return [public_product(row, cats.get(row.category_id)) | {"is_active": bool(row.is_active)} for row in rows]


@router.post("/products")
def create_product(payload: ProductIn, _: User = Depends(get_catalogue), db: Session = Depends(get_db)) -> dict:
    _check_enums(payload.condition, payload.availability)
    if db.scalar(select(Product).where(Product.slug == payload.slug)):
        raise HTTPException(status_code=400, detail="That product link is already used")
    category = _category(db, payload.category_slug)
    product = Product(
        category_id=category.id,
        name=payload.name.strip(),
        slug=payload.slug.strip().lower(),
        brand=payload.brand.strip(),
        summary=payload.summary.strip(),
        description=payload.description.strip(),
        price_kes=payload.price_kes,
        condition=payload.condition,
        country_of_origin="United Kingdom",
        availability=payload.availability,
        warranty=payload.warranty.strip(),
        returns_note=payload.returns_note.strip(),
        accessories=payload.accessories.strip(),
        known_defects=payload.known_defects.strip(),
        test_status=payload.test_status.strip(),
        stock=payload.stock,
        image=payload.image.strip() or PLACEHOLDER_IMAGE,
        featured=1 if payload.featured else 0,
        is_active=1 if payload.is_active else 0,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return public_product(product, category)


@router.patch("/products/{slug}")
def update_product(
    slug: str,
    payload: ProductPatch,
    _: User = Depends(get_catalogue),
    db: Session = Depends(get_db),
) -> dict:
    product = db.scalar(select(Product).where(Product.slug == slug))
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    data = payload.model_dump(exclude_unset=True)
    _check_enums(data.get("condition"), data.get("availability"))
    if "category_slug" in data:
        product.category_id = _category(db, data.pop("category_slug")).id
    if "featured" in data:
        product.featured = 1 if data.pop("featured") else 0
    if "is_active" in data:
        product.is_active = 1 if data.pop("is_active") else 0
    for key, value in data.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(product, key, value)
    db.commit()
    db.refresh(product)
    category = db.get(Category, product.category_id)
    return public_product(product, category) | {"is_active": bool(product.is_active)}


@router.get("/customers")
def customers(_: User = Depends(get_catalogue), db: Session = Depends(get_db)) -> list[dict]:
    users = db.scalars(select(User).where(User.role == "customer").order_by(User.id.desc())).all()
    orders = db.scalars(select(Order).order_by(Order.id.desc())).all()
    rows = [
        {
            "name": user.full_name,
            "email": user.email,
            "phone": user.phone,
            "orders": sum(1 for order in orders if order.user_id == user.id),
            "kind": "account",
        }
        for user in users
    ]
    seen = {user.phone for user in users if user.phone}
    for order in orders:
        if order.user_id is not None or order.phone in seen:
            continue
        seen.add(order.phone)
        rows.append(
            {
                "name": order.customer_name,
                "email": order.email,
                "phone": order.phone,
                "orders": sum(1 for item in orders if item.phone == order.phone and item.user_id is None),
                "kind": "guest",
            }
        )
    return rows


def _staff_public(user: User) -> dict:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
    }


def _clean_email(value: str) -> str:
    email = value.strip().lower()
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        raise HTTPException(status_code=400, detail="Enter a valid email")
    return email


@router.get("/staff")
def list_staff(_: User = Depends(get_admin), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(
        select(User).where(User.role.in_(STAFF_ROLES)).order_by(User.id.asc())
    ).all()
    return [_staff_public(row) for row in rows]


@router.post("/staff")
def create_staff(payload: StaffIn, _: User = Depends(get_admin), db: Session = Depends(get_db)) -> dict:
    if payload.role not in STAFF_ROLES:
        raise HTTPException(status_code=400, detail="Role must be cashier, manager, or admin")
    email = _clean_email(payload.email)
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        phone=normalize_phone(payload.phone),
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _staff_public(user)


def _header_key(value: object) -> str:
    return str(value or "").strip().lower().replace(" ", "_")


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _whole_number(value: object, label: str) -> tuple[int | None, str | None]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, f"{label} is missing"
    if isinstance(value, bool):
        return None, f"{label} must be a whole number"
    if isinstance(value, float):
        if not value.is_integer():
            return None, f"{label} must be a whole number"
        return int(value), None
    if isinstance(value, int):
        return value, None
    text = _cell_text(value).replace(",", "")
    if text.isdigit():
        return int(text), None
    return None, f"{label} must be a whole number"


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (slug or "item")[:140]


def _unique_slug(db: Session, name: str, taken: set[str]) -> str:
    base = _slugify(name)
    slug = base
    number = 2
    while slug in taken or db.scalar(select(Product.id).where(Product.slug == slug)):
        suffix = f"-{number}"
        slug = f"{base[: 160 - len(suffix)]}{suffix}"
        number += 1
    taken.add(slug)
    return slug


def _category_index(db: Session) -> dict[str, Category]:
    index: dict[str, Category] = {}
    for category in db.scalars(select(Category)).all():
        index[category.slug.casefold()] = category
        index[category.name.casefold()] = category
    return index


def _template_bytes() -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "Products"
    sheet.append([*IMPORT_REQUIRED, *IMPORT_OPTIONAL])
    sheet.append(
        [
            "Bosch combi drill",
            "Bosch",
            "tools",
            8500,
            "used",
            "local",
            2,
            "Tested in the shop",
            "7-day functional check",
            "Charger, case",
            "None",
            "Tested in the shop",
        ]
    )
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


@router.get("/products/template")
def product_template(_: User = Depends(get_catalogue)) -> Response:
    return Response(
        content=_template_bytes(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="joethuku-products.xlsx"'},
    )


@router.post("/products/import")
def import_products(
    file: UploadFile = File(...),
    _: User = Depends(get_catalogue),
    db: Session = Depends(get_db),
) -> dict:
    filename = (file.filename or "").lower()
    if not filename.endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Upload an Excel .xlsx file. Other types are not accepted")
    raw = file.file.read(MAX_IMPORT_BYTES + 1)
    if len(raw) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=400, detail="That spreadsheet is too large")
    if not raw.startswith(b"PK"):
        raise HTTPException(status_code=400, detail="That file is not an Excel workbook")
    try:
        book = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_vba=False)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="That file could not be read as an Excel workbook") from exc
    try:
        sheet = book.worksheets[0] if book.worksheets else None
        if sheet is None:
            raise HTTPException(status_code=400, detail="The workbook has no sheet")
        rows = list(sheet.iter_rows(values_only=True))
    finally:
        book.close()
    if not rows:
        raise HTTPException(status_code=400, detail="The spreadsheet is empty")
    headers = [_header_key(cell) for cell in rows[0]]
    missing = [name for name in IMPORT_REQUIRED if name not in headers]
    if missing:
        raise HTTPException(
            status_code=400,
            detail="The spreadsheet needs these columns: " + ", ".join(missing),
        )
    indexes = {name: headers.index(name) for name in (*IMPORT_REQUIRED, *IMPORT_OPTIONAL) if name in headers}
    data_rows: list[tuple[int, tuple]] = []
    for offset, row in enumerate(rows[1:], start=2):
        if row is None or all(cell is None or _cell_text(cell) == "" for cell in row):
            continue
        data_rows.append((offset, row))
        if len(data_rows) > MAX_IMPORT_ROWS:
            raise HTTPException(status_code=400, detail="Upload at most 500 products at a time")
    categories = _category_index(db)
    taken: set[str] = set()
    failed: list[dict[str, object]] = []
    added = 0
    for row_number, row in data_rows:
        def value(name: str) -> object:
            position = indexes.get(name)
            if position is None or position >= len(row):
                return None
            return row[position]

        name = _cell_text(value("name"))
        brand = _cell_text(value("brand"))
        summary = _cell_text(value("summary"))
        condition = _cell_text(value("condition")).lower()
        availability = _cell_text(value("availability")).lower()
        category_label = _cell_text(value("category"))
        price, price_error = _whole_number(value("price_kes"), "Price")
        stock, stock_error = _whole_number(value("stock"), "Stock")
        reason = ""
        if len(name) < 2:
            reason = "Name is missing"
        elif len(brand) < 1:
            reason = "Brand is missing"
        elif len(summary) < 2:
            reason = "Summary is missing"
        elif price_error:
            reason = price_error
        elif price is None or price < 1 or price > 10_000_000:
            reason = "Price must be a whole number of shillings"
        elif stock_error:
            reason = stock_error
        elif stock is None or stock < 0 or stock > 100000:
            reason = "Stock must be a whole number"
        elif condition not in CONDITIONS:
            reason = "Condition must be new, used, refurbished or damaged"
        elif availability not in AVAILABILITY:
            reason = "Availability must be local or on_order"
        elif category_label.casefold() not in categories:
            reason = "Unknown category"
        if reason:
            failed.append({"row": row_number, "reason": reason})
            continue
        category = categories[category_label.casefold()]
        product = Product(
            category_id=category.id,
            name=name[:160],
            slug=_unique_slug(db, name, taken),
            brand=brand[:80],
            summary=summary[:280],
            description=summary[:4000],
            price_kes=price or 0,
            condition=condition,
            country_of_origin="United Kingdom",
            availability=availability,
            warranty=_cell_text(value("warranty"))[:240] or "Ask in the shop",
            returns_note="See the returns page",
            accessories=_cell_text(value("accessories")),
            known_defects=_cell_text(value("known_defects")),
            test_status=_cell_text(value("test_status"))[:240],
            stock=stock or 0,
            image=PLACEHOLDER_IMAGE,
            featured=0,
            is_active=1,
        )
        db.add(product)
        added += 1
    if added:
        db.commit()
    return {"added": added, "failed": failed}
