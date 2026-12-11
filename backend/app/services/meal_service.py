"""Service layer for Meal Sessions, Hostel Meal Plans, and entitlement checks."""

from datetime import date as dt_date
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.enums import MealType, StudentCategory
from app.models.meal import MealSession
from app.models.student import MealPlan, Student
from app.models.user import AuditLog, User
from app.schemas.meal import (
    MealPlanCreate,
    MealPlanUpdate,
    MealSessionCreate,
    MealSessionUpdate,
)

_MEAL_TYPE_FLAG_MAP: dict[MealType, str] = {
    MealType.BREAKFAST: "breakfast",
    MealType.LUNCH: "lunch",
    MealType.DINNER: "dinner",
}


def _record_audit(
    db: Session,
    actor: User,
    action: str,
    details: str,
) -> None:
    """Attach an audit log entry for meal session or meal plan mutations."""
    db.add(
        AuditLog(
            user_id=actor.id,
            action=action,
            details=details,
        )
    )


def create_meal_session(
    db: Session,
    payload: MealSessionCreate,
    actor: User,
) -> MealSession:
    """Create a date-specific meal session, rejecting duplicate (date, meal_type)."""
    existing = db.scalar(
        select(MealSession).where(
            MealSession.date == payload.date,
            MealSession.meal_type == payload.meal_type,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"A {payload.meal_type.value} session already exists for "
                f"{payload.date.isoformat()}"
            ),
        )

    session = MealSession(
        date=payload.date,
        meal_type=payload.meal_type,
        start_time=payload.start_time,
        end_time=payload.end_time,
        day_scholar_price=payload.day_scholar_price,
        capacity=payload.capacity,
        is_open=payload.is_open,
    )
    db.add(session)
    db.flush()

    _record_audit(
        db,
        actor,
        "CREATE_MEAL_SESSION",
        (
            f"Admin '{actor.username}' created {session.meal_type.value} session "
            f"for {session.date.isoformat()} (id={session.id}, capacity={session.capacity}, "
            f"price={session.day_scholar_price}, is_open={session.is_open})"
        ),
    )
    db.commit()
    db.refresh(session)
    return session


def list_meal_sessions(
    db: Session,
    *,
    session_date: dt_date | None = None,
    is_open: bool | None = None,
) -> list[MealSession]:
    """List meal sessions with optional date and is_open filters."""
    filters = []
    if session_date is not None:
        filters.append(MealSession.date == session_date)
    if is_open is not None:
        filters.append(MealSession.is_open == is_open)

    stmt = (
        select(MealSession)
        .where(*filters)
        .order_by(MealSession.date.desc(), MealSession.start_time.asc())
    )
    return list(db.scalars(stmt).all())


def update_meal_session(
    db: Session,
    session_id: uuid.UUID,
    payload: MealSessionUpdate,
    actor: User,
) -> MealSession:
    """Update meal session timing, price, capacity, or open/closed state."""
    session = db.scalar(select(MealSession).where(MealSession.id == session_id))
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meal session not found",
        )

    updated_fields: list[str] = []
    if "start_time" in payload.model_fields_set and payload.start_time is not None:
        session.start_time = payload.start_time
        updated_fields.append("start_time")
    if "end_time" in payload.model_fields_set and payload.end_time is not None:
        session.end_time = payload.end_time
        updated_fields.append("end_time")
    if (
        "day_scholar_price" in payload.model_fields_set
        and payload.day_scholar_price is not None
    ):
        session.day_scholar_price = payload.day_scholar_price
        updated_fields.append(f"price={payload.day_scholar_price}")
    if "capacity" in payload.model_fields_set and payload.capacity is not None:
        session.capacity = payload.capacity
        updated_fields.append(f"capacity={payload.capacity}")
    if "is_open" in payload.model_fields_set and payload.is_open is not None:
        session.is_open = payload.is_open
        updated_fields.append(f"is_open={payload.is_open}")

    if session.end_time <= session.start_time:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="end_time must be after start_time",
        )

    _record_audit(
        db,
        actor,
        "UPDATE_MEAL_SESSION",
        (
            f"Admin '{actor.username}' updated meal session {session.date.isoformat()} "
            f"{session.meal_type.value} (id={session.id}, "
            f"fields={','.join(updated_fields) or 'none'})"
        ),
    )
    db.commit()
    db.refresh(session)
    return session


def create_meal_plan(
    db: Session,
    payload: MealPlanCreate,
    actor: User,
) -> MealPlan:
    """Assign a date-bound meal plan to an active HOSTEL student."""
    student = db.scalar(select(Student).where(Student.id == payload.student_id))
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Student not found",
        )
    if not student.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot assign a meal plan to an inactive student",
        )
    if student.category != StudentCategory.HOSTEL:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Meal plans can only be assigned to HOSTEL students",
        )

    plan = MealPlan(
        student_id=student.id,
        valid_from=payload.valid_from,
        valid_to=payload.valid_to,
        breakfast=payload.breakfast,
        lunch=payload.lunch,
        dinner=payload.dinner,
        is_active=payload.is_active,
    )
    db.add(plan)
    db.flush()

    _record_audit(
        db,
        actor,
        "CREATE_MEAL_PLAN",
        (
            f"Admin '{actor.username}' assigned meal plan for student "
            f"'{student.roll_number}' ({payload.valid_from.isoformat()} to "
            f"{payload.valid_to.isoformat()}, B={payload.breakfast}, "
            f"L={payload.lunch}, D={payload.dinner}, id={plan.id})"
        ),
    )
    db.commit()
    db.refresh(plan)
    plan.student = student
    return plan


def list_meal_plans(
    db: Session,
    *,
    student_id: uuid.UUID | None = None,
    is_active: bool | None = None,
) -> list[MealPlan]:
    """List hostel meal plans with optional student_id and is_active filters."""
    filters = []
    if student_id is not None:
        filters.append(MealPlan.student_id == student_id)
    if is_active is not None:
        filters.append(MealPlan.is_active == is_active)

    stmt = (
        select(MealPlan)
        .options(joinedload(MealPlan.student))
        .where(*filters)
        .order_by(MealPlan.valid_from.desc(), MealPlan.valid_to.desc())
    )
    return list(db.scalars(stmt).all())


def update_meal_plan(
    db: Session,
    plan_id: uuid.UUID,
    payload: MealPlanUpdate,
    actor: User,
) -> MealPlan:
    """Update or deactivate an existing hostel meal plan."""
    plan = db.scalar(
        select(MealPlan)
        .options(joinedload(MealPlan.student))
        .where(MealPlan.id == plan_id)
    )
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meal plan not found",
        )

    updated_fields: list[str] = []
    for field_name in (
        "valid_from",
        "valid_to",
        "breakfast",
        "lunch",
        "dinner",
        "is_active",
    ):
        if field_name in payload.model_fields_set:
            value = getattr(payload, field_name)
            if value is not None:
                setattr(plan, field_name, value)
                updated_fields.append(f"{field_name}={value}")

    if plan.valid_to < plan.valid_from:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="valid_to must be on or after valid_from",
        )

    _record_audit(
        db,
        actor,
        "UPDATE_MEAL_PLAN",
        (
            f"Admin '{actor.username}' updated meal plan for "
            f"'{plan.student.roll_number}' (id={plan.id}, "
            f"fields={','.join(updated_fields) or 'none'})"
        ),
    )
    db.commit()
    db.refresh(plan)
    return plan


def check_hostel_entitlement(
    db: Session,
    student: Student,
    meal_session: MealSession,
) -> tuple[bool, str]:
    """Evaluate whether a hostel student is entitled to the given meal session."""
    if not student.is_active:
        return False, "STUDENT_INACTIVE"

    if student.category != StudentCategory.HOSTEL:
        return False, "NOT_HOSTEL_STUDENT"

    meal_flag_attr = _MEAL_TYPE_FLAG_MAP[meal_session.meal_type]
    active_plans = list(
        db.scalars(
            select(MealPlan).where(
                MealPlan.student_id == student.id,
                MealPlan.is_active.is_(True),
                MealPlan.valid_from <= meal_session.date,
                MealPlan.valid_to >= meal_session.date,
            )
        ).all()
    )

    if any(getattr(plan, meal_flag_attr) for plan in active_plans):
        return True, "ENTITLED"

    return False, "ENTITLEMENT_MISSING"
