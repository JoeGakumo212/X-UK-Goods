from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import STATIC_DIR
from app.database import Base, SessionLocal, engine, get_db
from app.routers import admin, agent, auth, catalog, orders, pages
from app.seed import seed


def _ensure_columns() -> None:
    with engine.begin() as conn:
        rows = conn.execute(text("SHOW COLUMNS FROM users LIKE 'avatar'")).fetchall()
        if not rows:
            conn.execute(text("ALTER TABLE users ADD COLUMN avatar VARCHAR(240) NOT NULL DEFAULT ''"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _ensure_columns()
    db = SessionLocal()
    try:
        name = db.execute(text("SELECT DATABASE()")).scalar()
        if name != "joethuku":
            raise RuntimeError(f"Connected to {name!r}, expected database joethuku")
        seed(db)
    finally:
        db.close()
    yield


app = FastAPI(title="JoeThuku", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(orders.router)
app.include_router(admin.router)
app.include_router(agent.router)
app.include_router(pages.router)


@app.get("/api/health")
def health(db: Session = Depends(get_db)) -> dict:
    name = db.execute(text("SELECT DATABASE()")).scalar()
    return {"ok": True, "database": name}
