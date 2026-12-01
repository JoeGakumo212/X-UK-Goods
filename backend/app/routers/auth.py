import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import STATIC_DIR
from app.database import get_db
from app.deps import get_current_user, get_user_by_email
from app.models import User
from app.security import create_token, hash_password, verify_password
from app.services import normalize_phone

router = APIRouter(prefix="/api/auth", tags=["auth"])

AVATAR_DIR = STATIC_DIR / "avatars"
MAX_AVATAR_BYTES = 2_000_000
ALLOWED_AVATAR_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=180)
    phone: str = Field(min_length=9, max_length=20)
    password: str = Field(min_length=7, max_length=80)


class LoginIn(BaseModel):
    email: str = Field(min_length=2, max_length=180)
    password: str = Field(min_length=1, max_length=80)


class ProfileIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=3, max_length=180)
    phone: str = Field(min_length=9, max_length=20)


class PasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=80)
    new_password: str = Field(min_length=7, max_length=80)


def user_public(user: User) -> dict:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "avatar": user.avatar or "",
    }


def _remove_avatar_file(path: str) -> None:
    if not path.startswith("/static/avatars/"):
        return
    file_path = STATIC_DIR / "avatars" / Path(path).name
    if file_path.is_file():
        file_path.unlink()


def _clean_email(value: str) -> str:
    email = value.strip().lower()
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        raise HTTPException(status_code=400, detail="Enter a valid email")
    return email


def find_login_user(db: Session, identity: str) -> User | None:
    raw = identity.strip().lower()
    if not raw:
        return None
    user = get_user_by_email(db, raw)
    if user is not None:
        return user
    if "@" in raw:
        return None
    aliases = [f"{raw}@joethuku.ke"]
    return db.scalar(select(User).where(or_(User.email.in_(aliases), User.email == raw)))


@router.post("/register")
def register(payload: RegisterIn, db: Session = Depends(get_db)) -> dict:
    email = _clean_email(payload.email)
    if get_user_by_email(db, email):
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        phone=normalize_phone(payload.phone),
        password_hash=hash_password(payload.password),
        role="customer",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": create_token(user.id, user.role), "user": user_public(user)}


@router.post("/login")
def login(payload: LoginIn, db: Session = Depends(get_db)) -> dict:
    user = find_login_user(db, payload.email)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Username or password is wrong")
    return {"token": create_token(user.id, user.role), "user": user_public(user)}


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> dict:
    return user_public(user)


@router.patch("/me")
def update_profile(
    payload: ProfileIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    email = payload.email.strip().lower()
    if "@" in email:
        email = _clean_email(email)
    elif user.role in ("admin", "manager", "cashier") and email.isidentifier():
        email = f"{email}@joethuku.ke"
    else:
        raise HTTPException(status_code=400, detail="Enter a valid email")
    taken = db.scalar(select(User).where(User.email == email, User.id != user.id))
    if taken is not None:
        raise HTTPException(status_code=400, detail="That email is already used")
    user.full_name = payload.full_name.strip()
    user.email = email
    user.phone = normalize_phone(payload.phone)
    db.commit()
    db.refresh(user)
    return user_public(user)


@router.post("/password")
def change_password(
    payload: PasswordIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is wrong")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=400, detail="Choose a different new password")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"ok": True, "message": "Password updated"}


@router.post("/avatar")
async def upload_avatar(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    content_type = (file.content_type or "").lower()
    extension = ALLOWED_AVATAR_TYPES.get(content_type)
    if extension is None:
        raise HTTPException(status_code=400, detail="Upload a JPG, PNG, or WebP photo")
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="That photo file is empty")
    if len(raw) > MAX_AVATAR_BYTES:
        raise HTTPException(status_code=400, detail="Photo must be 2 MB or smaller")
    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    previous = user.avatar or ""
    filename = f"user-{user.id}-{uuid.uuid4().hex[:10]}{extension}"
    path = AVATAR_DIR / filename
    path.write_bytes(raw)
    user.avatar = f"/static/avatars/{filename}"
    db.commit()
    db.refresh(user)
    if previous and previous != user.avatar:
        _remove_avatar_file(previous)
    return user_public(user)


@router.delete("/avatar")
def remove_avatar(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    previous = user.avatar or ""
    user.avatar = ""
    db.commit()
    db.refresh(user)
    if previous:
        _remove_avatar_file(previous)
    return user_public(user)
