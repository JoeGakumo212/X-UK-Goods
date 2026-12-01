from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.security import decode_token

bearer = HTTPBearer(auto_error=False)


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User | None:
    if credentials is None:
        return None
    payload = decode_token(credentials.credentials)
    user = db.get(User, int(payload["sub"]))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in again")
    return user


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in required")
    return user


def _require_role(user: User, allowed: set[str], detail: str) -> User:
    if user.role not in allowed:
        raise HTTPException(status_code=403, detail=detail)
    return user


def get_staff(user: User = Depends(get_current_user)) -> User:
    return _require_role(user, {"admin", "manager", "cashier"}, "Staff access required")


def get_catalogue(user: User = Depends(get_current_user)) -> User:
    return _require_role(user, {"admin", "manager"}, "Catalogue access required")


def get_admin(user: User = Depends(get_current_user)) -> User:
    return _require_role(user, {"admin"}, "Admin access required")


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))
