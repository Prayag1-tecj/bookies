"""Creates the FastAPI app. Each feature slice's router gets mounted here."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError

from app import models  # noqa: F401  (registers every table, so foreign keys resolve)
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import install_error_handling
from app.features.auth.router import router as auth_router
from app.features.books import worker
from app.features.books.router import router as books_router
from app.features.books.service import fail_interrupted_books
from app.features.chat.router import router as chat_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        with SessionLocal() as db:
            fail_interrupted_books(db)
    except SQLAlchemyError:  # the app still starts, and the next restart tries again
        logger.exception("Could not check for interrupted books")
    yield
    worker.executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="Bookies API", lifespan=lifespan)

install_error_handling(app)  # before CORS, so error responses get CORS headers too

# Same methods, headers and cache time as django-cors-headers sends today.
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_allowed_origins,
    allow_methods=["DELETE", "GET", "OPTIONS", "PATCH", "POST", "PUT"],
    allow_headers=[
        "accept",
        "authorization",
        "content-type",
        "user-agent",
        "x-csrftoken",
        "x-requested-with",
    ],
    max_age=86400,
)

app.include_router(auth_router)
app.include_router(books_router)
app.include_router(chat_router)


@app.head("/api/health/", include_in_schema=False)  # some uptime monitors use HEAD
@app.get("/api/health/", tags=["health"])
def health_check() -> dict[str, str]:
    return {"status": "success", "message": "Bookies API is running"}
