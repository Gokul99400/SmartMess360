"""Service layer for Day-Scholar Payment Orders, Webhooks, and Receipts."""

import hashlib
import hmac
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models.enums import PaymentStatus, StudentCategory
from app.models.meal import MealSession, Payment
from app.models.student import Student
from app.models.user import AuditLog, User
from app.schemas.payment import (
    PaymentOrderCreate,
    PaymentOrderResponse,
    PaymentReceiptResponse,
    PaymentSandboxSimulateRequest,
    PaymentWebhookPayload,
    PaymentWebhookResponse,
)


def _record_audit(
    db: Session,
    user_id: uuid.UUID | None,
    action: str,
    details: str,
) -> None:
    """Attach an audit log entry for payment lifecycle or security events."""
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            details=details,
        )
    )


def compute_webhook_signature(
    order_id: str,
    payment_id: str,
    event_status: str,
) -> str:
    """Compute HMAC-SHA256 hex signature using configured webhook_secret."""
    message = f"{order_id}|{payment_id}|{event_status}".encode("utf-8")
    return hmac.new(
        settings.webhook_secret.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()


def list_day_scholars(
    db: Session,
    *,
    search: str | None = None,
) -> list[Student]:
    """Return active DAY_SCHOLAR students for staff/admin billing selection."""
    filters = [
        Student.category == StudentCategory.DAY_SCHOLAR,
        Student.is_active.is_(True),
    ]
    if search and search.strip():
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                Student.roll_number.ilike(term),
                Student.name.ilike(term),
            )
        )

    stmt = (
        select(Student)
        .where(*filters)
        .order_by(Student.roll_number.asc())
        .limit(200)
    )
    return list(db.scalars(stmt).all())


def _resolve_student(db: Session, payload: PaymentOrderCreate) -> Student:
    if payload.student_id is not None:
        student = db.scalar(select(Student).where(Student.id == payload.student_id))
        if student is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Student not found",
            )
        if (
            payload.roll_number is not None
            and student.roll_number.upper() != payload.roll_number.upper()
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provided student_id and roll_number do not match",
            )
        return student

    assert payload.roll_number is not None
    student = db.scalar(
        select(Student).where(func.upper(Student.roll_number) == payload.roll_number)
    )
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Student '{payload.roll_number}' not found",
        )
    return student


def create_payment_order(
    db: Session,
    payload: PaymentOrderCreate,
    actor: User,
) -> PaymentOrderResponse:
    """Create a PENDING payment order priced strictly from meal_session.day_scholar_price."""
    student = _resolve_student(db, payload)
    if not student.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot create payment order for an inactive student",
        )
    if student.category != StudentCategory.DAY_SCHOLAR:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Hostel students do not require per-meal payment orders",
        )

    meal_session = db.scalar(
        select(MealSession).where(MealSession.id == payload.meal_session_id)
    )
    if meal_session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meal session not found",
        )
    if not meal_session.is_open:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot create payment order for a closed meal session",
        )

    existing_paid = db.scalar(
        select(Payment).where(
            Payment.student_id == student.id,
            Payment.meal_session_id == meal_session.id,
            Payment.status == PaymentStatus.PAID,
        )
    )
    if existing_paid is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Student '{student.roll_number}' already has a PAID payment "
                "for this meal session"
            ),
        )

    amount = meal_session.day_scholar_price
    order_id = f"order_{settings.payment_provider}_{uuid.uuid4().hex[:16]}"

    payment = Payment(
        student_id=student.id,
        meal_session_id=meal_session.id,
        amount=amount,
        status=PaymentStatus.PENDING,
        provider_reference=order_id,
    )
    db.add(payment)
    db.flush()

    _record_audit(
        db,
        actor.id,
        "CREATE_PAYMENT_ORDER",
        (
            f"Operator '{actor.username}' created {settings.payment_provider} order "
            f"'{order_id}' for '{student.roll_number}' "
            f"({meal_session.date.isoformat()} {meal_session.meal_type.value}, "
            f"amount={amount})"
        ),
    )
    db.commit()
    db.refresh(payment)

    return PaymentOrderResponse(
        payment_id=payment.id,
        order_id=order_id,
        student_id=student.id,
        student_roll_number=student.roll_number,
        student_name=student.name,
        meal_session_id=meal_session.id,
        meal_date=meal_session.date,
        meal_type=meal_session.meal_type,
        amount=payment.amount,
        currency="INR",
        status=payment.status,
        provider=settings.payment_provider,
        checkout_payload={
            "key_id": settings.payment_key_id,
            "order_id": order_id,
            "amount_paise": int(payment.amount * 100),
            "currency": "INR",
            "student_roll_number": student.roll_number,
            "meal_date": meal_session.date.isoformat(),
            "meal_type": meal_session.meal_type.value,
        },
        created_at=payment.created_at,
    )


def process_payment_webhook(
    db: Session,
    payload: PaymentWebhookPayload,
    signature_header: str | None,
) -> PaymentWebhookResponse:
    """Verify HMAC webhook signature and transition payment order status idempotently."""
    expected_signature = compute_webhook_signature(
        payload.order_id,
        payload.payment_id,
        payload.event_status,
    )
    provided = (signature_header or "").strip()

    if not provided or not hmac.compare_digest(expected_signature, provided):
        _record_audit(
            db,
            None,
            "PAYMENT_WEBHOOK_INVALID_SIGNATURE",
            (
                f"Rejected payment webhook for order '{payload.order_id}' "
                "due to missing or invalid X-Webhook-Signature"
            ),
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing webhook signature",
        )

    payment = db.scalar(
        select(Payment)
        .where(
            or_(
                Payment.provider_reference == payload.order_id,
                Payment.provider_reference.like(f"{payload.order_id}:%"),
            )
        )
        .with_for_update()
    )
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Payment order '{payload.order_id}' not found",
        )

    if payment.status == PaymentStatus.PAID:
        return PaymentWebhookResponse(
            status="ALREADY_PAID",
            order_id=payload.order_id,
            payment_id=payload.payment_id,
            message="Webhook already processed",
        )

    if payment.status == PaymentStatus.FAILED:
        if payload.event_status == "FAILED":
            return PaymentWebhookResponse(
                status="FAILED",
                order_id=payload.order_id,
                payment_id=payload.payment_id,
                message="Webhook already processed as FAILED",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Payment order already marked FAILED; create a new order",
        )

    if payment.status != PaymentStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Payment order in terminal status '{payment.status.value}'",
        )

    new_status = (
        PaymentStatus.PAID if payload.event_status == "PAID" else PaymentStatus.FAILED
    )
    payment.status = new_status
    payment.provider_reference = f"{payload.order_id}:{payload.payment_id}"[:128]

    _record_audit(
        db,
        None,
        f"PAYMENT_WEBHOOK_{payload.event_status}",
        (
            f"Verified webhook updated order '{payload.order_id}' "
            f"(payment_id='{payload.payment_id}') to {new_status.value}"
        ),
    )
    db.commit()

    return PaymentWebhookResponse(
        status=new_status.value,
        order_id=payload.order_id,
        payment_id=payload.payment_id,
        message=f"Payment verified and marked {new_status.value}",
    )


def simulate_sandbox_webhook(
    db: Session,
    payload: PaymentSandboxSimulateRequest,
    actor: User,
) -> PaymentWebhookResponse:
    """Trigger the real signed webhook verification pipeline in local mock mode."""
    if settings.payment_provider.lower() != "mock":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Sandbox simulation is only enabled when PAYMENT_PROVIDER=mock",
        )

    mock_payment_id = f"pay_mock_{uuid.uuid4().hex[:14]}"
    signature = compute_webhook_signature(
        payload.order_id,
        mock_payment_id,
        payload.event_status,
    )
    _record_audit(
        db,
        actor.id,
        "SANDBOX_SIMULATE_PAYMENT",
        (
            f"Operator '{actor.username}' triggered sandbox {payload.event_status} "
            f"webhook for order '{payload.order_id}'"
        ),
    )
    db.commit()

    webhook_payload = PaymentWebhookPayload(
        order_id=payload.order_id,
        payment_id=mock_payment_id,
        event_status=payload.event_status,
    )
    return process_payment_webhook(db, webhook_payload, signature)


def list_payments(
    db: Session,
    *,
    meal_session_id: uuid.UUID | None = None,
    student_id: uuid.UUID | None = None,
    status_filter: PaymentStatus | None = None,
) -> list[Payment]:
    """List day-scholar payments with optional session, student, and status filters."""
    filters = []
    if meal_session_id is not None:
        filters.append(Payment.meal_session_id == meal_session_id)
    if student_id is not None:
        filters.append(Payment.student_id == student_id)
    if status_filter is not None:
        filters.append(Payment.status == status_filter)

    stmt = (
        select(Payment)
        .options(
            joinedload(Payment.student),
            joinedload(Payment.meal_session),
        )
        .where(*filters)
        .order_by(Payment.created_at.desc())
        .limit(200)
    )
    return list(db.scalars(stmt).all())


def get_payment_receipt(
    db: Session,
    payment_id: uuid.UUID,
) -> PaymentReceiptResponse:
    """Return formatted receipt details for a specific payment record."""
    payment = db.scalar(
        select(Payment)
        .options(
            joinedload(Payment.student),
            joinedload(Payment.meal_session),
        )
        .where(Payment.id == payment_id)
    )
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found",
        )

    return PaymentReceiptResponse(
        receipt_number=f"RCPT-{str(payment.id)[:8].upper()}",
        payment_id=payment.id,
        student_roll_number=payment.student.roll_number,
        student_name=payment.student.name,
        meal_date=payment.meal_session.date,
        meal_type=payment.meal_session.meal_type,
        amount=payment.amount,
        currency="INR",
        status=payment.status,
        provider_reference=payment.provider_reference,
        created_at=payment.created_at,
    )
