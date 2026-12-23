"""Domain service for reading and updating the authenticated user's profile."""

from typing import Optional

from sqlalchemy.orm import Session

from app.core.constants import (
    default_coords_for_city,
    normalize_allergens,
    normalize_city,
    normalize_diet,
)
from app.models.user import User, UserProfile
from app.schemas.profile import ProfileResponse, ProfileUpdateRequest


def get_or_create_profile(db: Session, user: User) -> UserProfile:
    """Return the user's profile, creating a safe default row if absent."""
    if user.profile is not None:
        return user.profile
    lat, lng = default_coords_for_city("Bengaluru")
    profile = UserProfile(
        user_id=user.id,
        full_name="",
        delivery_address="",
        city="Bengaluru",
        lat=lat,
        lng=lng,
        diet="veg",
        allergens=[],
        default_budget=500,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def serialize_profile(user: User, profile: UserProfile) -> ProfileResponse:
    """Convert User + UserProfile into a safe public response schema."""
    return ProfileResponse(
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
        updated_at=profile.updated_at,
    )


def update_profile(
    db: Session,
    user: User,
    payload: ProfileUpdateRequest,
) -> ProfileResponse:
    """Apply validated updates to the authenticated user's own profile only."""
    profile = get_or_create_profile(db, user)

    if payload.full_name is not None:
        profile.full_name = payload.full_name.strip()
    if payload.delivery_address is not None:
        profile.delivery_address = payload.delivery_address.strip()
    if payload.city is not None:
        new_city = normalize_city(payload.city)
        if new_city:
            profile.city = new_city
            # Refresh default coords when city changes without explicit lat/lng
            if payload.lat is None and payload.lng is None:
                lat, lng = default_coords_for_city(new_city)
                profile.lat = lat
                profile.lng = lng
    if payload.lat is not None:
        profile.lat = payload.lat
    if payload.lng is not None:
        profile.lng = payload.lng
    if payload.diet is not None:
        profile.diet = normalize_diet(payload.diet)
    if payload.allergens is not None:
        profile.allergens = normalize_allergens(payload.allergens)
    if payload.default_budget is not None:
        profile.default_budget = payload.default_budget

    db.add(profile)
    db.commit()
    db.refresh(profile)
    return serialize_profile(user, profile)
