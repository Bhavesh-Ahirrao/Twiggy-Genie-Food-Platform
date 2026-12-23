"""Authenticated user profile routes (/api/profile)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.profile import ProfileResponse, ProfileUpdateRequest
from app.services.profile_service import (
    get_or_create_profile,
    serialize_profile,
    update_profile,
)

router = APIRouter(prefix="/api/profile", tags=["User Profile"])


@router.get("", response_model=ProfileResponse)
def read_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Fetch the authenticated user's own preference profile."""
    profile = get_or_create_profile(db, current_user)
    return serialize_profile(current_user, profile)


@router.put("", response_model=ProfileResponse)
def modify_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Update the authenticated user's own dietary, allergen, location, and budget preferences."""
    return update_profile(db, current_user, payload)
