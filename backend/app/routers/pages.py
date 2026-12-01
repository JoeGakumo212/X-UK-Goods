from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import TEMPLATES_DIR
from app.database import get_db
from app.models import Category, Product
from app.services import ZONES, brands, category_map, list_products, product_by_slug

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.filters["kes"] = lambda value: f"KES {int(value):,}"

CONDITION_LABELS = {
    "new": "New",
    "used": "Used",
    "refurbished": "Refurbished",
    "damaged": "Damaged",
}
AVAILABILITY_LABELS = {
    "local": "Kenya · in the shop",
    "on_order": "Kenya · on order from the UK",
}
PAGE_SIZE = 12


def _shop_href(filters: dict, page: int) -> str:
    data = {key: value for key, value in filters.items() if value}
    if page > 1:
        data["page"] = str(page)
    query = urlencode(data)
    return "/shop" + (f"?{query}" if query else "")


def ctx(request: Request, db: Session, **extra):
    categories = db.scalars(select(Category).order_by(Category.name)).all()
    base = {
        "request": request,
        "categories": categories,
        "condition_labels": CONDITION_LABELS,
        "availability_labels": AVAILABILITY_LABELS,
        "zones": ZONES,
    }
    base.update(extra)
    return base


def _optional_int(value: str) -> int | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    featured = list(
        db.scalars(
            select(Product).where(Product.is_active == 1, Product.featured == 1).order_by(Product.id.desc())
        ).all()
    )
    spotlight = featured[:3]
    if len(spotlight) < 3:
        seen = {item.id for item in spotlight}
        extras = db.scalars(
            select(Product).where(Product.is_active == 1).order_by(Product.id.desc())
        ).all()
        for item in extras:
            if item.id not in seen:
                spotlight.append(item)
            if len(spotlight) == 3:
                break
    covers: dict[int, str] = {}
    categories = db.scalars(select(Category).order_by(Category.name)).all()
    for category in categories:
        sample = db.scalar(
            select(Product)
            .where(Product.category_id == category.id, Product.is_active == 1)
            .order_by(Product.featured.desc(), Product.id.desc())
        )
        covers[category.id] = sample.image if sample else ""
    arrivals = list(
        db.scalars(
            select(Product)
            .where(Product.is_active == 1)
            .order_by(Product.created_at.desc(), Product.id.desc())
            .limit(8)
        ).all()
    )
    return templates.TemplateResponse(
        "home.html",
        ctx(request, db, featured=featured, spotlight=spotlight, category_covers=covers, arrivals=arrivals),
    )


@router.get("/shop", response_class=HTMLResponse)
def shop(request: Request, db: Session = Depends(get_db)):
    params = request.query_params
    filters = {
        "q": params.get("q", ""),
        "category": params.get("category", ""),
        "condition": params.get("condition", ""),
        "brand": params.get("brand", ""),
        "availability": params.get("availability", ""),
        "min_price": params.get("min_price", ""),
        "max_price": params.get("max_price", ""),
        "sort": params.get("sort", "newest"),
    }
    sort = filters["sort"] if filters["sort"] in ("newest", "price_asc", "price_desc") else "newest"
    filters["sort"] = sort
    requested = _optional_int(params.get("page", "")) or 1
    _rows, total = list_products(
        db,
        q=filters["q"],
        category=filters["category"],
        condition=filters["condition"],
        brand=filters["brand"],
        availability=filters["availability"],
        min_price=_optional_int(filters["min_price"]),
        max_price=_optional_int(filters["max_price"]),
        sort=sort,
    )
    page_count = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(1, requested), page_count)
    products, total = list_products(
        db,
        q=filters["q"],
        category=filters["category"],
        condition=filters["condition"],
        brand=filters["brand"],
        availability=filters["availability"],
        min_price=_optional_int(filters["min_price"]),
        max_price=_optional_int(filters["max_price"]),
        sort=sort,
        page=page,
        page_size=PAGE_SIZE,
    )
    return templates.TemplateResponse(
        "shop.html",
        ctx(
            request,
            db,
            products=products,
            filters=filters,
            brand_options=brands(db),
            category_map=category_map(db),
            page=page,
            page_count=page_count,
            page_size=PAGE_SIZE,
            total=total,
            prev_href=_shop_href(filters, page - 1) if page > 1 else "",
            next_href=_shop_href(filters, page + 1) if page < page_count else "",
            page_links=[{"n": n, "href": _shop_href(filters, n), "current": n == page} for n in range(1, page_count + 1)],
        ),
    )


@router.get("/product/{slug}", response_class=HTMLResponse)
def product_page(slug: str, request: Request, db: Session = Depends(get_db)):
    product = product_by_slug(db, slug)
    category = db.get(Category, product.category_id)
    related = db.scalars(
        select(Product)
        .where(Product.category_id == product.category_id, Product.id != product.id, Product.is_active == 1)
        .limit(3)
    ).all()
    return templates.TemplateResponse(
        "product.html",
        ctx(request, db, product=product, category=category, related=related, category_map=category_map(db)),
    )


@router.get("/cart", response_class=HTMLResponse)
def cart(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse("cart.html", ctx(request, db))


@router.get("/checkout", response_class=HTMLResponse)
def checkout(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse("checkout.html", ctx(request, db))


@router.get("/track", response_class=HTMLResponse)
def track(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse("track.html", ctx(request, db))


@router.get("/login", response_class=HTMLResponse)
@router.get("/account", response_class=HTMLResponse)
def account(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse("account.html", ctx(request, db))


@router.get("/wishlist", response_class=HTMLResponse)
def wishlist(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse("wishlist.html", ctx(request, db))


@router.get("/admin", response_class=HTMLResponse)
def admin(request: Request, db: Session = Depends(get_db)):
    categories = db.scalars(select(Category).order_by(Category.name)).all()
    return templates.TemplateResponse("admin.html", ctx(request, db, admin_categories=categories))


LEGAL = {
    "returns": (
        "Returns and refunds",
        [
            "New items that are still unused, with the packaging we sold them in, can be returned within 7 days of collection or delivery for a refund of the item price. Delivery fees are refunded only when we sent the wrong item.",
            "Used and refurbished items have a 7-day functional check. Bring the item back if it does not do what the test notes on the product page said it would do.",
            "Damaged items are sold as seen. The known defects on the product page are part of the sale, and those items are not returnable.",
            "On-order goods can be cancelled before they leave the UK. After they arrive in Kamangu they follow the same rules as shop stock.",
            "Refunds go back by M-Pesa to the number on the order, after we have the item and have checked it against the product notes.",
            "Bring returns to the shop on Kamangu–Gikambura Road, next to Shell Texco, with your order number.",
        ],
    ),
    "terms": (
        "Terms of sale",
        [
            "JoeThuku sells ex-UK goods online and at the shop on Kamangu–Gikambura Road, next to Shell Texco, Kenya. Prices are in Kenyan shillings.",
            "Each product page states the condition: New, Used, Refurbished or Damaged. Country of origin is the United Kingdom. Location is Kenya, either in the shop or on order.",
            "Placing an order reserves local stock. If we cannot confirm your M-Pesa payment, we cancel the order and put the stock back.",
            "The only payment method at launch is M-Pesa. You give us the Safaricom number the payment will come from. We mark the payment received in the shop before the goods are released. This website does not show a till or paybill number.",
            "Delivery fees depend on the area and how many pieces are in the order. Collection from the shop is free. The checkout page shows the fee before you place the order.",
            "On-order items are bought in from the UK. Timing is usually two to four weeks and is not a guaranteed delivery date.",
            "Risk in the goods passes when you collect them, or when our rider hands them to you.",
        ],
    ),
    "privacy": (
        "Privacy",
        [
            "We collect the name, phone number, email if you give one, delivery address, and the items you order. We use them to fulfil the order, confirm the M-Pesa payment, and reach you about collection or delivery.",
            "Account passwords are stored as a hash. We do not sell customer lists.",
            "Order records stay on the shop system so we can handle returns and warranty claims.",
            "To correct a name, phone or address on an order, contact the shop with your order number.",
        ],
    ),
}


@router.get("/{page}", response_class=HTMLResponse)
def legal(page: str, request: Request, db: Session = Depends(get_db)):
    if page not in LEGAL:
        raise HTTPException(status_code=404, detail="Page not found")
    title, paragraphs = LEGAL[page]
    return templates.TemplateResponse(
        "legal.html",
        ctx(request, db, title=title, paragraphs=paragraphs),
    )
