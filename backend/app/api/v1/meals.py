"""Meal Session management endpoints (/api/v1/meals)."""

from datetime import date as dt_date
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.database import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.meal import (
    MealSessionCreate,
    MealSessionResponse,
    MealSessionUpdate,
)
from app.services import meal_service

router = APIRouter(prefix="/meals", tags=["Meal Sessions"])


@router.post(
    "",
    response_model=MealSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_meal_session(
    payload: MealSessionCreate,
    db: Annotated[Session, Depends(get_db)],
    current_admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
) -> MealSessionResponse:
    """Create a date-specific meal session (ADMIN-only)."""
    session = meal_service.create_meal_session(db, payload, current_admin)
    return MealSessionResponse.model_validate(session)


@router.get("/active", response_model=list[MealSessionResponse])
def list_active_meal_sessions(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.STAFF))],
) -> list[MealSessionResponse]:
    """Return currently open meal sessions (ADMIN or STAFF)."""
    sessions = meal_service.list_meal_sessions(db, is_open=True)
    return [MealSessionResponse.model_validate(item) for item in sessions]


@router.get("", response_model=list[MealSessionResponse])
def list_meal_sessions(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.STAFF))],
    date: dt_date | None = Query(default=None),
    is_open: bool | None = Query(default=None),
) -> list[MealSessionResponse]:
    """List meal sessions with optional date and is_open filters (ADMIN or STAFF)."""
    sessions = meal_service.list_meal_sessions(
        db,
        session_date=date,
        is_open=is_open,
    )
    return [MealSessionResponse.model_validate(item) for item in sessions]


@router.patch("/{session_id}", response_model=MealSessionResponse)
def update_meal_session(
    session_id: uuid.UUID,
    payload: MealSessionUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
) -> MealSessionResponse:
    """Update meal session timing, price, capacity, or open/closed state (ADMIN-only)."""
    session = meal_service.update_meal_session(
        db,
        session_id,
        payload,
        current_admin,
    )
    return MealSessionResponse.model_validate(session)
