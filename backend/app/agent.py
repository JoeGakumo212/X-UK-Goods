import base64
import json
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile
from openai import OpenAI
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import OPENAI_API_KEY, OPENAI_MODEL, STATIC_DIR
from app.models import Category, Product
from app.services import AVAILABILITY, CONDITIONS, category_map, public_product

PLACEHOLDER_IMAGE = "/static/products/placeholder.svg"
MAX_IMAGE_BYTES = 5_000_000
ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
PRODUCT_DIR = STATIC_DIR / "products"

SYSTEM_PROMPT = """
You are JoeThuku shop desk assistant for staff in Kamangu, Kenya.
Help with stock and with product photos from the UK goods shop.

Rules:
- Be brief and practical. Use Kenyan Shillings (KES) as whole numbers.
- When the user uploads a product photo, describe what you see: likely name/brand, condition
  (new / used / refurbished / damaged), visible accessories, defects, and a short customer-facing
  summary. Then ask for price and whether to save a draft listing.
- Prefer tool calls to change stock or create drafts. Do not invent stock numbers.
- Condition must be one of: new, used, refurbished, damaged.
- Availability must be local (in the shop) or on_order.
- When saving a draft, leave is_active false so staff review before it appears on the website.
- If several products match a stock request, list them and ask which one.
""".strip()

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_products",
            "description": "Find products by name, brand, or slug so you can update stock or check what is in the shop.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Name, brand, or slug fragment"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stock_summary",
            "description": "Summarise catalogue stock: low stock, sold out, and items still available.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_stock",
            "description": "Set absolute stock for one product, or adjust it (for example sold 1 → delta -1).",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string", "description": "Exact product slug when known"},
                    "query": {"type": "string", "description": "Name/brand search if slug unknown"},
                    "stock": {"type": "integer", "description": "Absolute stock count"},
                    "delta": {"type": "integer", "description": "Change in stock, e.g. -1 when one sold"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_draft_product",
            "description": "Create an inactive draft product from a photo briefing. Staff publish later.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "brand": {"type": "string"},
                    "category_slug": {
                        "type": "string",
                        "description": "One of: baby, beauty, clothing, electronics, household, tools, vehicle-parts",
                    },
                    "summary": {"type": "string"},
                    "description": {"type": "string"},
                    "price_kes": {"type": "integer"},
                    "condition": {"type": "string"},
                    "availability": {"type": "string"},
                    "stock": {"type": "integer"},
                    "warranty": {"type": "string"},
                    "returns_note": {"type": "string"},
                    "accessories": {"type": "string"},
                    "known_defects": {"type": "string"},
                    "test_status": {"type": "string"},
                    "image": {"type": "string", "description": "Image path like /static/products/file.jpg"},
                },
                "required": [
                    "name",
                    "brand",
                    "category_slug",
                    "summary",
                    "description",
                    "price_kes",
                    "condition",
                    "availability",
                    "stock",
                ],
            },
        },
    },
]


def _client() -> OpenAI:
    if not OPENAI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Add OPENAI_API_KEY to backend/.env, then restart the shop desk agent",
        )
    return OpenAI(api_key=OPENAI_API_KEY)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (slug or "item")[:140]


def _unique_slug(db: Session, name: str) -> str:
    base = _slugify(name)
    slug = base
    number = 2
    while db.scalar(select(Product.id).where(Product.slug == slug)):
        suffix = f"-{number}"
        slug = f"{base[: 160 - len(suffix)]}{suffix}"
        number += 1
    return slug


def _product_brief(product: Product, category: Category | None) -> dict:
    return {
        "slug": product.slug,
        "name": product.name,
        "brand": product.brand,
        "stock": product.stock,
        "price_kes": product.price_kes,
        "condition": product.condition,
        "availability": product.availability,
        "is_active": bool(product.is_active),
        "category": category.slug if category else None,
        "image": product.image,
    }


def _find_products(db: Session, query: str, limit: int = 8) -> list[Product]:
    like = f"%{query.strip()}%"
    return list(
        db.scalars(
            select(Product)
            .where(
                or_(
                    Product.name.ilike(like),
                    Product.brand.ilike(like),
                    Product.slug.ilike(like),
                )
            )
            .order_by(Product.id.desc())
            .limit(limit)
        ).all()
    )


def _resolve_one(db: Session, slug: str | None, query: str | None) -> Product | dict:
    if slug:
        product = db.scalar(select(Product).where(Product.slug == slug.strip().lower()))
        if product is None:
            return {"error": f"No product with slug {slug}"}
        return product
    if not query or not query.strip():
        return {"error": "Provide a product slug or name"}
    matches = _find_products(db, query, limit=5)
    if not matches:
        return {"error": f"No product matched {query!r}"}
    if len(matches) > 1:
        cats = category_map(db)
        return {
            "error": "Several products matched. Ask the staff which slug to use.",
            "matches": [_product_brief(item, cats.get(item.category_id)) for item in matches],
        }
    return matches[0]


def save_product_image(upload: UploadFile) -> tuple[str, bytes, str]:
    content_type = (upload.content_type or "").lower()
    extension = ALLOWED_IMAGE_TYPES.get(content_type)
    if extension is None:
        raise HTTPException(status_code=400, detail="Upload a JPG, PNG, or WebP photo")
    raw = upload.file.read(MAX_IMAGE_BYTES + 1)
    if not raw:
        raise HTTPException(status_code=400, detail="That photo file is empty")
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="Photo must be 5 MB or smaller")
    PRODUCT_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"agent-{uuid.uuid4().hex[:12]}{extension}"
    path = PRODUCT_DIR / filename
    path.write_bytes(raw)
    return f"/static/products/{filename}", raw, content_type


def _run_tool(db: Session, name: str, arguments: dict) -> dict:
    cats = category_map(db)
    if name == "search_products":
        rows = _find_products(db, arguments.get("query") or "", limit=10)
        return {
            "products": [_product_brief(row, cats.get(row.category_id)) for row in rows],
            "count": len(rows),
        }
    if name == "stock_summary":
        rows = db.scalars(select(Product).order_by(Product.stock.asc(), Product.name.asc())).all()
        sold_out = [row for row in rows if row.stock <= 0 and row.availability == "local"]
        low = [row for row in rows if 0 < row.stock <= 2]
        available = [row for row in rows if row.stock > 0]
        return {
            "total_products": len(rows),
            "available": len(available),
            "sold_out": [_product_brief(row, cats.get(row.category_id)) for row in sold_out[:20]],
            "low_stock": [_product_brief(row, cats.get(row.category_id)) for row in low[:20]],
            "units_in_shop": int(db.scalar(select(func.coalesce(func.sum(Product.stock), 0))) or 0),
        }
    if name == "update_stock":
        stock = arguments.get("stock")
        delta = arguments.get("delta")
        if stock is None and delta is None:
            return {"error": "Provide stock or delta"}
        resolved = _resolve_one(db, arguments.get("slug"), arguments.get("query"))
        if isinstance(resolved, dict):
            return resolved
        product = resolved
        before = product.stock
        if stock is not None:
            if not isinstance(stock, int) or stock < 0 or stock > 100000:
                return {"error": "Stock must be a whole number from 0 to 100000"}
            product.stock = stock
        else:
            if not isinstance(delta, int):
                return {"error": "Delta must be a whole number"}
            product.stock = max(0, min(100000, product.stock + delta))
        db.commit()
        db.refresh(product)
        return {
            "updated": True,
            "before": before,
            "after": product.stock,
            "product": _product_brief(product, cats.get(product.category_id)),
        }
    if name == "create_draft_product":
        condition = str(arguments.get("condition") or "").strip().lower()
        availability = str(arguments.get("availability") or "local").strip().lower()
        if condition not in CONDITIONS:
            return {"error": "Condition must be new, used, refurbished or damaged"}
        if availability not in AVAILABILITY:
            return {"error": "Availability must be local or on_order"}
        category = db.scalar(select(Category).where(Category.slug == arguments.get("category_slug")))
        if category is None:
            return {"error": "Unknown category_slug"}
        try:
            price = int(arguments["price_kes"])
            stock = int(arguments.get("stock") or 1)
        except (KeyError, TypeError, ValueError):
            return {"error": "price_kes and stock must be whole numbers"}
        if price < 1 or price > 10_000_000:
            return {"error": "price_kes out of range"}
        if stock < 0 or stock > 100000:
            return {"error": "stock out of range"}
        name_text = str(arguments.get("name") or "").strip()
        brand = str(arguments.get("brand") or "").strip()
        summary = str(arguments.get("summary") or "").strip()
        description = str(arguments.get("description") or "").strip()
        if len(name_text) < 2 or len(brand) < 1 or len(summary) < 2 or len(description) < 2:
            return {"error": "name, brand, summary and description are required"}
        image = str(arguments.get("image") or "").strip() or PLACEHOLDER_IMAGE
        if image.startswith("/static/products/"):
            file_name = Path(image).name
            if not (PRODUCT_DIR / file_name).is_file() and image != PLACEHOLDER_IMAGE:
                image = PLACEHOLDER_IMAGE
        else:
            image = PLACEHOLDER_IMAGE
        product = Product(
            category_id=category.id,
            name=name_text[:160],
            slug=_unique_slug(db, name_text),
            brand=brand[:80],
            summary=summary[:280],
            description=description[:4000],
            price_kes=price,
            condition=condition,
            country_of_origin="United Kingdom",
            availability=availability,
            warranty=str(arguments.get("warranty") or "Ask in the shop")[:240],
            returns_note=str(arguments.get("returns_note") or "See the returns page")[:240],
            accessories=str(arguments.get("accessories") or ""),
            known_defects=str(arguments.get("known_defects") or ""),
            test_status=str(arguments.get("test_status") or "Awaiting shop test")[:240],
            stock=stock,
            image=image,
            featured=0,
            is_active=0,
        )
        db.add(product)
        db.commit()
        db.refresh(product)
        return {
            "created": True,
            "draft": True,
            "product": public_product(product, category) | {"is_active": False},
            "note": "Draft saved. Turn on 'On sale' in Products when ready to publish.",
        }
    return {"error": f"Unknown tool {name}"}


def run_agent(
    db: Session,
    *,
    message: str,
    history: list[dict] | None = None,
    image_path: str | None = None,
    image_bytes: bytes | None = None,
    image_content_type: str | None = None,
) -> dict:
    text = (message or "").strip()
    if not text and not image_bytes:
        raise HTTPException(status_code=400, detail="Send a message or a product photo")
    if not text and image_bytes:
        text = (
            "Please brief this product photo for JoeThuku: suggest name, brand, category, "
            "condition, defects, accessories, summary, description, and a fair KES price band. "
            "Ask me before saving a draft if price is unclear."
        )

    client = _client()
    messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
    for item in (history or [])[-12:]:
        role = item.get("role")
        content = item.get("content")
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            messages.append({"role": role, "content": content.strip()[:4000]})

    user_content: list[dict] = [{"type": "text", "text": text[:4000]}]
    if image_bytes and image_content_type:
        encoded = base64.b64encode(image_bytes).decode("ascii")
        user_content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:{image_content_type};base64,{encoded}"},
            }
        )
        if image_path:
            user_content.append(
                {
                    "type": "text",
                    "text": f"Saved shop image path for drafts: {image_path}",
                }
            )
    messages.append({"role": "user", "content": user_content})

    actions: list[dict] = []
    reply = ""
    for _ in range(4):
        response = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=messages,
            tools=TOOLS,
            temperature=0.2,
        )
        choice = response.choices[0].message
        tool_calls = choice.tool_calls or []
        if not tool_calls:
            reply = (choice.content or "").strip()
            break
        messages.append(
            {
                "role": "assistant",
                "content": choice.content,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.function.name,
                            "arguments": call.function.arguments,
                        },
                    }
                    for call in tool_calls
                ],
            }
        )
        for call in tool_calls:
            try:
                arguments = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                arguments = {}
            if not isinstance(arguments, dict):
                arguments = {}
            if call.function.name == "create_draft_product" and image_path and not arguments.get("image"):
                arguments["image"] = image_path
            result = _run_tool(db, call.function.name, arguments)
            actions.append({"tool": call.function.name, "arguments": arguments, "result": result})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result)[:8000],
                }
            )
    else:
        reply = "I updated what I could. Check the Products tab if a draft was saved."

    if not reply:
        reply = "Done. Check stock or Products if you expected a change."

    return {
        "reply": reply,
        "image": image_path,
        "actions": actions,
        "model": OPENAI_MODEL,
    }
