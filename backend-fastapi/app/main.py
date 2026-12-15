"""Creates the FastAPI app. Each feature slice's router gets mounted here."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import models  # noqa: F401  (registers every table, so foreign keys resolve)
from app.core.config import get_settings

app = FastAPI(title="Bookies API")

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


@app.head("/api/health/", include_in_schema=False)  # some uptime monitors use HEAD
@app.get("/api/health/", tags=["health"])
def health_check() -> dict[str, str]:
    return {"status": "success", "message": "Bookies API is running"}
