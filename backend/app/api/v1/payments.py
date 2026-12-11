"""Day-Scholar Billing, Payment Orders, Webhook & Receipt endpoints (/api/v1/payments)."""

from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.database import get_db
from app.models.enums import PaymentStatus, UserRole
from app.models.user import User
from app.schemas.payment import (
    DayScholarOption,
    PaymentOrderCreate,
    PaymentOrderResponse,
    PaymentReceiptResponse,
    PaymentRecordResponse,
    PaymentSandboxSimulateRequest,
    PaymentWebhookPayload,
    PaymentWebhookResponse,
)
from app.services import payment_service

router = APIRouter(prefix="/payments", tags=["Payments & Billing"])


@router.get("/day-scholars", response_model=list[DayScholarOption])
def list_day_scholars_for_billing(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.STAFF))],
    search: str | None = Query(default=None, max_length=150),
) -> list[DayScholarOption]:
    """List active DAY_SCHOLAR students for billing order creation (ADMIN or STAFF)."""
    students = payment_service.list_day_scholars(db, search=search)
    return [
        DayScholarOption(
            id=s.id,
            roll_number=s.roll_number,
            name=s.name,
            department=s.department,
        )
        for s in students
    ]


@router.post(
    "/orders",
    response_model=PaymentOrderResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_payment_order(
    payload: PaymentOrderCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[
        User, Depends(require_roles(UserRole.ADMIN, UserRole.STAFF))
    ],
) -> PaymentOrderResponse:
    """Create a PENDING day-scholar meal payment order (ADMIN or STAFF)."""
    return payment_service.create_payment_order(db, payload, current_user)


@router.post("/webhook", response_model=PaymentWebhookResponse)
def payment_webhook(
    payload: PaymentWebhookPayload,
    db: Annotated[Session, Depends(get_db)],
    x_webhook_signature: Annotated[
        str | None, Header(alias="X-Webhook-Signature")
    ] = None,
) -> PaymentWebhookResponse:
    """Verify HMAC-SHA256 X-Webhook-Signature and update payment status idempotently."""
    return payment_service.process_payment_webhook(db, payload, x_webhook_signature)


@router.post("/sandbox/simulate", response_model=PaymentWebhookResponse)
def simulate_sandbox_payment(
    payload: PaymentSandboxSimulateRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[
        User, Depends(require_roles(UserRole.ADMIN, UserRole.STAFF))
    ],
) -> PaymentWebhookResponse:
    """Simulate a verified PAID or FAILED webhook in mock sandbox mode (ADMIN or STAFF)."""
    return payment_service.simulate_sandbox_webhook(db, payload, current_user)


@router.get("", response_model=list[PaymentRecordResponse])
def list_payments(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.STAFF))],
    meal_session_id: uuid.UUID | None = Query(default=None),
    student_id: uuid.UUID | None = Query(default=None),
    status_filter: PaymentStatus | None = Query(default=None, alias="status"),
) -> list[PaymentRecordResponse]:
    """List day-scholar payment records with optional filters (ADMIN or STAFF)."""
    payments = payment_service.list_payments(
        db,
        meal_session_id=meal_session_id,
        student_id=student_id,
        status_filter=status_filter,
    )
    return [PaymentRecordResponse.from_model(p) for p in payments]


@router.get("/{payment_id}/receipt", response_model=PaymentReceiptResponse)
def read_payment_receipt(
    payment_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.STAFF))],
) -> PaymentReceiptResponse:
    """Return formatted receipt details for a payment (ADMIN or STAFF)."""
    return payment_service.get_payment_receipt(db, payment_id)
