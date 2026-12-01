from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Category, Product
from app.services import brands, category_map, list_products, product_by_slug, public_product

router = APIRouter(prefix="/api", tags=["catalog"])


@router.get("/categories")
def categories(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Category).order_by(Category.name)).all()
    return [{"name": row.name, "slug": row.slug, "blurb": row.blurb} for row in rows]


@router.get("/catalog")
def catalog(
    q: str = "",
    category: str = "",
    condition: str = "",
    brand: str = "",
    availability: str = "",
    min_price: int | None = None,
    max_price: int | None = None,
    sort: str = "newest",
    page: int = Query(1, ge=1),
    page_size: int = Query(0, ge=0, le=48),
    db: Session = Depends(get_db),
) -> dict:
    size = page_size or None
    products, total = list_products(
        db,
        q=q,
        category=category,
        condition=condition,
        brand=brand,
        availability=availability,
        min_price=min_price,
        max_price=max_price,
        sort=sort,
        page=page,
        page_size=size,
    )
    cats = category_map(db)
    pages = 1 if not size else max(1, (total + size - 1) // size)
    return {
        "products": [public_product(product, cats.get(product.category_id)) for product in products],
        "brands": brands(db),
        "total": total,
        "page": 1 if not size else page,
        "page_size": total if not size else size,
        "pages": pages,
    }


@router.get("/products/{slug}")
def product_detail(slug: str, db: Session = Depends(get_db)) -> dict:
    product = product_by_slug(db, slug)
    category = db.get(Category, product.category_id)
    related = db.scalars(
        select(Product)
        .where(
            Product.category_id == product.category_id,
            Product.id != product.id,
            Product.is_active == 1,
        )
        .limit(3)
    ).all()
    cats = category_map(db)
    return {
        "product": public_product(product, category),
        "related": [public_product(item, cats.get(item.category_id)) for item in related],
    }


@router.get("/delivery-quote")
def delivery_quote(
    zone: str = Query(...),
    items: int = Query(1, ge=1, le=50),
) -> dict:
    from app.services import ZONES, delivery_fee

    fee = delivery_fee(zone, items)
    return {"zone": zone, "label": ZONES[zone][0], "items": items, "delivery_fee": fee}
