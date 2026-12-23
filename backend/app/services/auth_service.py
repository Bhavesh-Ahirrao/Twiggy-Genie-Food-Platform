"""Domain services for user authentication, fresh eval users, and JWT issuance."""

from dataclasses import dataclass
import secrets
from typing import List, Optional, Tuple
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import (
    default_coords_for_city,
    normalize_allergens,
    normalize_city,
    normalize_diet,
)
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User, UserProfile


class AuthServiceError(Exception):
    """Base domain error for auth operations."""


class DuplicateEmailError(AuthServiceError):
    """Raised when attempting to register an already existing email."""


class InvalidCredentialsError(AuthServiceError):
    """Raised when email/password authentication fails."""


@dataclass
class UserContext:
    """Authenticated user context shared across REST API, commerce services, MCP, and Genie."""

    user_id: str
    email: str
    full_name: str
    delivery_address: str
    city: str
    lat: Optional[float]
    lng: Optional[float]
    diet: str
    allergens: List[str]
    default_budget: int
    is_eval: bool = False


def build_user_context(user: User) -> UserContext:
    """Construct an immutable preference context from an authenticated User ORM instance."""
    profile = user.profile
    if profile is None:
        return UserContext(
            user_id=user.id,
            email=user.email,
            full_name="",
            delivery_address="",
            city="Bengaluru",
            lat=default_coords_for_city("Bengaluru")[0],
            lng=default_coords_for_city("Bengaluru")[1],
            diet="veg",
            allergens=[],
            default_budget=500,
            is_eval=user.is_eval,
        )
    return UserContext(
        user_id=user.id,
        email=user.email,
        full_name=profile.full_name,
        delivery_address=profile.delivery_address,
        city=profile.city,
        lat=profile.lat,
        lng=profile.lng,
        diet=profile.diet,
        allergens=list(profile.allergens or []),
        default_budget=profile.default_budget,
        is_eval=user.is_eval,
    )


def register_user(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str = "",
    delivery_address: str = "",
    city: str = "Bengaluru",
    diet: str = "veg",
    allergens: Optional[List[str]] = None,
    default_budget: int = 500,
) -> Tuple[User, str]:
    """Create a new user + profile and return (User, access_token)."""
    normalized_email = email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise DuplicateEmailError("An account with this email already exists")

    canonical_city = normalize_city(city) or "Bengaluru"
    lat, lng = default_coords_for_city(canonical_city)

    user = User(
        email=normalized_email,
        password_hash=hash_password(password),
        is_active=True,
        is_eval=False,
        token_version=1,
    )
    profile = UserProfile(
        user=user,
        full_name=full_name.strip(),
        delivery_address=delivery_address.strip(),
        city=canonical_city,
        lat=lat,
        lng=lng,
        diet=normalize_diet(diet),
        allergens=normalize_allergens(allergens),
        default_budget=default_budget,
    )
    db.add(user)
    db.add(profile)
    db.commit()
    db.refresh(user)

    token = create_access_token(
        user_id=user.id,
        token_version=user.token_version,
        token_type="access",
    )
    return user, token


def authenticate_user(db: Session, *, email: str, password: str) -> Tuple[User, str]:
    """Verify credentials and return (User, access_token)."""
    normalized_email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not user.is_active:
        raise InvalidCredentialsError("Invalid email or password")
    if not verify_password(password, user.password_hash):
        raise InvalidCredentialsError("Invalid email or password")

    token = create_access_token(
        user_id=user.id,
        token_version=user.token_version,
        token_type="access",
    )
    return user, token


def logout_user(db: Session, user: User) -> None:
    """Revoke all active JWTs for the user by incrementing token_version."""
    user.token_version += 1
    db.add(user)
    db.commit()


def create_eval_user_token(
    db: Session,
    *,
    diet: str,
    allergens: Optional[List[str]],
    city: str,
    budget: Optional[int] = 500,
) -> Tuple[User, str]:
    """Create a fresh isolated evaluation user with exact preferences and return bearer token."""
    canonical_city = normalize_city(city) or "Bengaluru"
    lat, lng = default_coords_for_city(canonical_city)
    unique_suffix = uuid.uuid4().hex
    eval_email = f"eval-{unique_suffix}@twiggy-genie.local"
    random_password = secrets.token_urlsafe(32)

    user = User(
        email=eval_email,
        password_hash=hash_password(random_password),
        is_active=True,
        is_eval=True,
        token_version=1,
    )
    profile = UserProfile(
        user=user,
        full_name="Evaluation User",
        delivery_address=f"{canonical_city} City Center",
        city=canonical_city,
        lat=lat,
        lng=lng,
        diet=normalize_diet(diet),
        allergens=normalize_allergens(allergens),
        default_budget=500 if budget is None else int(budget),
    )
    db.add(user)
    db.add(profile)
    db.commit()
    db.refresh(user)

    token = create_access_token(
        user_id=user.id,
        token_version=user.token_version,
        token_type="eval",
    )
    return user, token
