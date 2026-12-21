from fastapi import APIRouter

from app.core.deps import CurrentUser, DbSession, unauthorized
from app.core.errors import ApiError
from app.core.security import TokenError, create_token, read_token
from app.features.auth import service
from app.features.auth.models import User
from app.features.auth.schemas import (
    AccessToken,
    LoginRequest,
    ProfileResponse,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    TokenPair,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Plain def, not async def: hashing and database calls block, so they run in the thread pool.


@router.post("/register/", status_code=201)
def register(body: RegisterRequest, db: DbSession) -> RegisterResponse:
    try:
        service.register(db, body.username, body.email, body.password)
    except service.UsernameTaken:
        message = "A user with that username already exists."
        raise ApiError(400, {"username": [message]}) from None
    return RegisterResponse()


@router.post("/login/")
def login(body: LoginRequest, db: DbSession) -> TokenPair:
    user = service.authenticate(db, body.username, body.password)
    if user is None:
        raise unauthorized({"detail": "No active account found with the given credentials"})
    return TokenPair(
        refresh=create_token(user.id, "refresh"), access=create_token(user.id, "access")
    )


@router.post("/refresh/")
def refresh(body: RefreshRequest, db: DbSession) -> AccessToken:
    try:
        user_id = read_token(body.refresh, "refresh")
    except TokenError as error:
        raise unauthorized({"detail": str(error), "code": "token_not_valid"}) from None
    if db.get(User, user_id) is None:
        raise unauthorized({"detail": "User not found", "code": "user_not_found"})
    return AccessToken(access=create_token(user_id, "access"))


@router.get("/profile/", response_model=ProfileResponse)
def profile(user: CurrentUser) -> User:
    return user
