"""Admin-only Hostel Meal Plan / Entitlement endpoints (/api/v1/entitlements)."""

from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.database import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.meal import MealPlanCreate, MealPlanResponse, MealPlanUpdate
from app.services import meal_service

router = APIRouter(prefix="/entitlements", tags=["Hostel Entitlements"])


@router.post(
    "",
    response_model=MealPlanResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_meal_plan(
    payload: MealPlanCreate,
    db: Annotated[Session, Depends(get_db)],
    current_admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
) -> MealPlanResponse:
    """Assign a hostel student meal plan (ADMIN-only)."""
    plan = meal_service.create_meal_plan(db, payload, current_admin)
    return MealPlanResponse.from_model(plan)


@router.get("", response_model=list[MealPlanResponse])
def list_meal_plans(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    student_id: uuid.UUID | None = Query(default=None),
    is_active: bool | None = Query(default=None),
) -> list[MealPlanResponse]:
    """List hostel meal plans with optional student_id and is_active filters (ADMIN-only)."""
    plans = meal_service.list_meal_plans(
        db,
        student_id=student_id,
        is_active=is_active,
    )
    return [MealPlanResponse.from_model(plan) for plan in plans]


@router.patch("/{plan_id}", response_model=MealPlanResponse)
def update_meal_plan(
    plan_id: uuid.UUID,
    payload: MealPlanUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
) -> MealPlanResponse:
    """Update or deactivate a hostel meal plan (ADMIN-only)."""
    plan = meal_service.update_meal_plan(db, plan_id, payload, current_admin)
    return MealPlanResponse.from_model(plan)
