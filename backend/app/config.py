import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required (set it in backend/.env or as a host secret)")
    return value


MYSQL_HOST = os.environ.get("MYSQL_HOST", "127.0.0.1").strip()
MYSQL_PORT = int(os.environ.get("MYSQL_PORT", "3306"))
MYSQL_USER = _required("MYSQL_USER")
MYSQL_PASSWORD = _required("MYSQL_PASSWORD")
MYSQL_DATABASE = _required("MYSQL_DATABASE")
JWT_SECRET = _required("JWT_SECRET")
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@joethuku.ke").strip().lower()
ADMIN_PASSWORD = _required("ADMIN_PASSWORD")
ADMIN_FULL_NAME = os.environ.get("ADMIN_FULL_NAME", "JoeThuku Admin").strip()
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"

if MYSQL_DATABASE != "joethuku":
    raise RuntimeError("MYSQL_DATABASE must be joethuku")

DATABASE_URL = (
    "mysql+pymysql://"
    f"{quote_plus(MYSQL_USER)}:{quote_plus(MYSQL_PASSWORD)}"
    f"@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DATABASE}?charset=utf8mb4"
)

if not DATABASE_URL.startswith("mysql+pymysql://"):
    raise RuntimeError("This shop requires MySQL")

APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
TEMPLATES_DIR = FRONTEND_DIR / "templates"
STATIC_DIR = FRONTEND_DIR / "static"
ACCESS_TOKEN_HOURS = 12
