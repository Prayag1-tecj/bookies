"""Error responses in the JSON shapes the frontend already knows from Django REST Framework.

FastAPI's defaults differ: 422 instead of 400, and a list instead of {"field": ["message"]}.
"""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class ApiError(Exception):
    """Raise anywhere in a request to answer with this status and JSON body."""

    def __init__(self, status_code: int, body: dict, headers: dict[str, str] | None = None):
        super().__init__(body)
        self.status_code = status_code
        self.body = body
        self.headers = headers


def field_message(error: dict) -> str:
    """Django REST Framework's wording for one Pydantic error."""
    context = error.get("ctx", {})
    match error["type"]:
        case "missing":
            return "This field is required."
        case "string_type" if error["input"] is None:
            return "This field may not be null."
        case "string_type" | "string_unicode":
            return "Not a valid string."
        case "string_too_short" if context["min_length"] == 1:
            return "This field may not be blank."
        case "string_too_short":
            return f"Ensure this field has at least {context['min_length']} characters."
        case "string_too_long":
            return f"Ensure this field has no more than {context['max_length']} characters."
        case "value_error":
            return str(context["error"])
        case _:
            return error["msg"]


def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(exc.body, exc.status_code, headers=exc.headers)


def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    body: dict[str, list[str]] = {}
    for error in exc.errors():
        if error["type"] == "json_invalid":
            return JSONResponse({"detail": f"JSON parse error - {error['ctx']['error']}"}, 400)
        # loc is ("body", "email"), or just ("body",) when the body is not an object.
        field = str(error["loc"][1]) if len(error["loc"]) > 1 else "non_field_errors"
        body.setdefault(field, []).append(field_message(error))
    return JSONResponse(body, 400)


class CatchUnexpectedErrors:
    """Turns a crash into a JSON 500.

    Starlette's own 500 page is sent outside the CORS middleware, so the browser hides it and
    the frontend reports "cannot reach the server". This runs inside CORS instead.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        started = False

        async def tracking_send(message):
            nonlocal started
            started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception:
            if started:
                raise  # part of the answer is already sent; the server logs it
            logger.exception("Unhandled error on %s %s", scope["method"], scope["path"])
            response = JSONResponse({"detail": "Internal server error."}, 500)
            await response(scope, receive, send)


def install_error_handling(app: FastAPI) -> None:
    """Call before adding the CORS middleware: the last one added is the outermost."""
    app.add_exception_handler(ApiError, handle_api_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_middleware(CatchUnexpectedErrors)
