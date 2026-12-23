"""Authentication API routes (/api/auth/*)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    LogoutResponse,
    SignupRequest,
    UserSummaryResponse,
)
from app.services.auth_service import (
    DuplicateEmailError,
    InvalidCredentialsError,
    authenticate_user,
    logout_user,
    register_user,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/signup", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    """Register a new user account with a preference profile and return a JWT."""
    try:
        user, token = register_user(
            db,
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
            delivery_address=payload.delivery_address,
            city=payload.city,
            diet=payload.diet,
            allergens=payload.allergens,
            default_budget=payload.default_budget,
        )
    except DuplicateEmailError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return AuthTokenResponse(
        access_token=token,
        token_type="bearer",
        user=UserSummaryResponse.model_validate(user),
    )


@router.post("/login", response_model=AuthTokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    """Authenticate an existing user and return a signed JWT bearer token."""
    try:
        user, token = authenticate_user(
            db,
            email=payload.email,
            password=payload.password,
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    return AuthTokenResponse(
        access_token=token,
        token_type="bearer",
        user=UserSummaryResponse.model_validate(user),
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Revoke all active tokens for the authenticated user."""
    logout_user(db, current_user)
    return LogoutResponse(message="Logged out successfully")


@router.get("/me", response_model=UserSummaryResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserSummaryResponse:
    """Return safe account details for the currently authenticated user."""
    return UserSummaryResponse.model_validate(current_user)
