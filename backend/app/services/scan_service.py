"""Transaction-safe barcode scan verification and live occupancy service."""

from datetime import datetime, timezone
import logging
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.security import hash_barcode
from app.models.enums import (
    AttendanceDirection,
    AttendanceResult,
    PaymentStatus,
    StudentCategory,
)
from app.models.meal import AttendanceEvent, MealSession, MealVisit, Payment
from app.models.student import Student
from app.models.user import User
from app.schemas.scan import (
    OccupancyResponse,
    RecentScanEvent,
    ScanProcessRequest,
    ScanProcessResponse,
)
from app.services.meal_service import check_hostel_entitlement

logger = logging.getLogger(__name__)


def _count_open_visits(db: Session, meal_session_id: uuid.UUID) -> int:
    """Count currently occupied seats (meal_visits with exit_time IS NULL)."""
    return (
        db.scalar(
            select(func.count(MealVisit.id)).where(
                MealVisit.meal_session_id == meal_session_id,
                MealVisit.exit_time.is_(None),
            )
        )
        or 0
    )


def _format_student_display(student: Student | None) -> str | None:
    if student is None:
        return None
    return f"{student.name} / {student.roll_number}"


def _record_rejection(
    db: Session,
    *,
    meal_session: MealSession,
    student: Student | None,
    direction: AttendanceDirection,
    reason_code: str,
    occupancy: int,
    message: str,
) -> ScanProcessResponse:
    """Persist a REJECTED attendance_events row and return structured response."""
    db.add(
        AttendanceEvent(
            student_id=student.id if student is not None else None,
            meal_session_id=meal_session.id,
            direction=direction,
            result=AttendanceResult.REJECTED,
            reason=reason_code,
        )
    )
    db.commit()

    return ScanProcessResponse(
        result=AttendanceResult.REJECTED,
        reason_code=reason_code,
        student_display=_format_student_display(student),
        category=student.category if student is not None else None,
        direction=direction,
        occupancy=occupancy,
        capacity=meal_session.capacity,
        message=message,
    )


def process_scan(
    db: Session,
    payload: ScanProcessRequest,
    actor: User,
) -> ScanProcessResponse:
    """Verify barcode scan and atomically update meal_visits & attendance_events."""
    # Lock the meal_session row for this transaction to prevent capacity races.
    meal_session = db.scalar(
        select(MealSession)
        .where(MealSession.id == payload.meal_session_id)
        .with_for_update()
    )
    if meal_session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meal session not found",
        )

    if payload.device_request_id:
        logger.debug(
            "Processing scan device_request_id=%s actor=%s session=%s direction=%s",
            payload.device_request_id,
            actor.username,
            meal_session.id,
            payload.direction.value,
        )

    current_occupancy = _count_open_visits(db, meal_session.id)

    # 1. Session open check
    if not meal_session.is_open:
        return _record_rejection(
            db,
            meal_session=meal_session,
            student=None,
            direction=payload.direction,
            reason_code="SESSION_CLOSED",
            occupancy=current_occupancy,
            message="Meal session is closed. Scans are not permitted.",
        )

    # 2. HMAC-SHA256 barcode lookup (never log raw barcode_value)
    barcode_digest = hash_barcode(payload.barcode_value)
    student = db.scalar(
        select(Student).where(Student.barcode_hash == barcode_digest)
    )
    if student is None:
        return _record_rejection(
            db,
            meal_session=meal_session,
            student=None,
            direction=payload.direction,
            reason_code="STUDENT_NOT_FOUND",
            occupancy=current_occupancy,
            message="Unrecognized barcode. Student is not registered.",
        )

    # 3. Student active check
    if not student.is_active:
        return _record_rejection(
            db,
            meal_session=meal_session,
            student=student,
            direction=payload.direction,
            reason_code="STUDENT_INACTIVE",
            occupancy=current_occupancy,
            message=f"{student.name} ({student.roll_number}) is marked inactive.",
        )

    open_visit = db.scalar(
        select(MealVisit).where(
            MealVisit.student_id == student.id,
            MealVisit.meal_session_id == meal_session.id,
            MealVisit.exit_time.is_(None),
        )
    )

    # 4. ENTRY workflow
    if payload.direction == AttendanceDirection.ENTRY:
        if open_visit is not None:
            return _record_rejection(
                db,
                meal_session=meal_session,
                student=student,
                direction=payload.direction,
                reason_code="DUPLICATE_ENTRY",
                occupancy=current_occupancy,
                message=f"Duplicate entry blocked: {student.name} is already inside.",
            )

        if student.category == StudentCategory.HOSTEL:
            eligible, reason_code = check_hostel_entitlement(db, student, meal_session)
            if not eligible:
                return _record_rejection(
                    db,
                    meal_session=meal_session,
                    student=student,
                    direction=payload.direction,
                    reason_code=reason_code,
                    occupancy=current_occupancy,
                    message=(
                        f"Hostel entitlement missing for {student.name} "
                        f"({meal_session.meal_type.value})."
                    ),
                )
        else:
            paid_payment = db.scalar(
                select(Payment).where(
                    Payment.student_id == student.id,
                    Payment.meal_session_id == meal_session.id,
                    Payment.status == PaymentStatus.PAID,
                )
            )
            if paid_payment is None:
                return _record_rejection(
                    db,
                    meal_session=meal_session,
                    student=student,
                    direction=payload.direction,
                    reason_code="PAYMENT_REQUIRED",
                    occupancy=current_occupancy,
                    message=(
                        f"Payment required: no PAID record found for Day Scholar "
                        f"{student.name} ({student.roll_number})."
                    ),
                )

        if current_occupancy >= meal_session.capacity:
            return _record_rejection(
                db,
                meal_session=meal_session,
                student=student,
                direction=payload.direction,
                reason_code="CAPACITY_FULL",
                occupancy=current_occupancy,
                message=(
                    f"Dining hall at capacity ({current_occupancy}/{meal_session.capacity}). "
                    "Entry cannot be approved."
                ),
            )

        db.add(
            MealVisit(
                student_id=student.id,
                meal_session_id=meal_session.id,
                entry_time=datetime.now(timezone.utc),
                exit_time=None,
            )
        )
        db.add(
            AttendanceEvent(
                student_id=student.id,
                meal_session_id=meal_session.id,
                direction=AttendanceDirection.ENTRY,
                result=AttendanceResult.APPROVED,
                reason="OK",
            )
        )
        db.commit()

        new_occupancy = current_occupancy + 1
        return ScanProcessResponse(
            result=AttendanceResult.APPROVED,
            reason_code="OK",
            student_display=_format_student_display(student),
            category=student.category,
            direction=AttendanceDirection.ENTRY,
            occupancy=new_occupancy,
            capacity=meal_session.capacity,
            message=f"Entry approved for {student.name} ({student.roll_number}).",
        )

    # 5. EXIT workflow
    if open_visit is None:
        return _record_rejection(
            db,
            meal_session=meal_session,
            student=student,
            direction=payload.direction,
            reason_code="NO_OPEN_VISIT",
            occupancy=current_occupancy,
            message=f"No active entry found for {student.name} ({student.roll_number}).",
        )

    open_visit.exit_time = datetime.now(timezone.utc)
    db.add(
        AttendanceEvent(
            student_id=student.id,
            meal_session_id=meal_session.id,
            direction=AttendanceDirection.EXIT,
            result=AttendanceResult.APPROVED,
            reason="OK",
        )
    )
    db.commit()

    new_occupancy = max(0, current_occupancy - 1)
    return ScanProcessResponse(
        result=AttendanceResult.APPROVED,
        reason_code="OK",
        student_display=_format_student_display(student),
        category=student.category,
        direction=AttendanceDirection.EXIT,
        occupancy=new_occupancy,
        capacity=meal_session.capacity,
        message=f"Exit approved for {student.name} ({student.roll_number}).",
    )


def get_occupancy(
    db: Session,
    meal_session_id: uuid.UUID,
) -> OccupancyResponse:
    """Return live occupancy count and last 10 attendance events for a session."""
    meal_session = db.scalar(
        select(MealSession).where(MealSession.id == meal_session_id)
    )
    if meal_session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meal session not found",
        )

    occupancy = _count_open_visits(db, meal_session.id)
    available = max(0, meal_session.capacity - occupancy)

    events = list(
        db.scalars(
            select(AttendanceEvent)
            .options(joinedload(AttendanceEvent.student))
            .where(AttendanceEvent.meal_session_id == meal_session.id)
            .order_by(AttendanceEvent.timestamp.desc())
            .limit(10)
        ).all()
    )

    recent_events = [
        RecentScanEvent(
            id=ev.id,
            student_display=_format_student_display(ev.student),
            direction=ev.direction,
            result=ev.result,
            reason=ev.reason,
            timestamp=ev.timestamp,
        )
        for ev in events
    ]

    return OccupancyResponse(
        meal_session_id=meal_session.id,
        occupancy=occupancy,
        capacity=meal_session.capacity,
        available=available,
        recent_events=recent_events,
    )
