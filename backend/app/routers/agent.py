import json

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.agent import run_agent, save_product_image
from app.config import OPENAI_API_KEY, OPENAI_MODEL
from app.database import get_db
from app.deps import get_catalogue
from app.models import User

router = APIRouter(prefix="/api/admin/agent", tags=["agent"])


def _parse_history(raw: str | None) -> list[dict]:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(value, list):
        return []
    cleaned: list[dict] = []
    for item in value[-12:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            cleaned.append({"role": role, "content": content.strip()[:4000]})
    return cleaned


@router.get("/status")
def agent_status(_: User = Depends(get_catalogue)) -> dict:
    return {
        "ready": bool(OPENAI_API_KEY),
        "model": OPENAI_MODEL if OPENAI_API_KEY else None,
        "hint": None
        if OPENAI_API_KEY
        else "Add OPENAI_API_KEY to backend/.env and restart the server",
    }


@router.post("/chat")
async def agent_chat(
    message: str = Form(""),
    history: str = Form("[]"),
    image: UploadFile | None = File(None),
    _: User = Depends(get_catalogue),
    db: Session = Depends(get_db),
) -> dict:
    image_path = None
    image_bytes = None
    image_type = None
    if image is not None and image.filename:
        image_path, image_bytes, image_type = save_product_image(image)
    return run_agent(
        db,
        message=message,
        history=_parse_history(history),
        image_path=image_path,
        image_bytes=image_bytes,
        image_content_type=image_type,
    )
