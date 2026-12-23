"""Mandatory automated evaluation token endpoint (/api/eval/token)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.eval import EvalTokenRequest, EvalTokenResponse
from app.services.auth_service import create_eval_user_token

router = APIRouter(prefix="/api/eval", tags=["Evaluation"])


@router.post("/token", response_model=EvalTokenResponse, status_code=status.HTTP_200_OK)
def issue_eval_token(
    payload: EvalTokenRequest,
    db: Session = Depends(get_db),
) -> EvalTokenResponse:
    """Create a fresh isolated evaluation user with exact preferences and return bearer token."""
    _user, token = create_eval_user_token(
        db,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget=payload.budget,
    )
    return EvalTokenResponse(token=token)
