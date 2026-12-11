"""Pydantic schemas for Day-Scholar Billing, Payment Orders, Webhooks, and Receipts."""

from datetime import date as dt_date, datetime
from decimal import Decimal
from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.enums import MealType, PaymentStatus
from app.models.meal import Payment


class DayScholarOption(BaseModel):
    """Minimal active day-scholar record for billing order selection."""

    id: uuid.UUID
    roll_number: str
    name: str
    department: str


class PaymentOrderCreate(BaseModel):
    """Request payload to create a day-scholar meal payment order."""

    student_id: uuid.UUID | None = None
    roll_number: str | None = Field(default=None, min_length=1, max_length=64)
    meal_session_id: uuid.UUID

    @field_validator("roll_number")
    @classmethod
    def normalize_roll_number(cls, value: str | None) -> str | None:
        """Trim and uppercase roll_number when supplied."""
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("roll_number must not be blank")
        return cleaned

    @model_validator(mode="after")
    def require_student_identifier(self) -> "PaymentOrderCreate":
        """Ensure either student_id or roll_number is provided."""
        if self.student_id is None and self.roll_number is None:
            raise ValueError("Either student_id or roll_number must be provided")
        return self


class PaymentOrderResponse(BaseModel):
    """Created day-scholar payment order and sandbox checkout payload."""

    payment_id: uuid.UUID
    order_id: str
    student_id: uuid.UUID
    student_roll_number: str
    student_name: str
    meal_session_id: uuid.UUID
    meal_date: dt_date
    meal_type: MealType
    amount: Decimal
    currency: str = "INR"
    status: PaymentStatus
    provider: str
    checkout_payload: dict[str, Any]
    created_at: datetime


class PaymentWebhookPayload(BaseModel):
    """Signed webhook payload verifying a payment order outcome."""

    order_id: str = Field(..., min_length=1, max_length=128)
    payment_id: str = Field(..., min_length=1, max_length=128)
    event_status: Literal["PAID", "FAILED"]


class PaymentWebhookResponse(BaseModel):
    """Webhook processing outcome."""

    status: str
    order_id: str
    payment_id: str | None = None
    message: str


class PaymentSandboxSimulateRequest(BaseModel):
    """Sandbox helper request for triggering a signed mock webhook locally."""

    order_id: str = Field(..., min_length=1, max_length=128)
    event_status: Literal["PAID", "FAILED"] = "PAID"


class PaymentRecordResponse(BaseModel):
    """Payment ledger item with student and meal session details."""

    id: uuid.UUID
    student_id: uuid.UUID
    student_roll_number: str
    student_name: str
    meal_session_id: uuid.UUID
    meal_date: dt_date
    meal_type: MealType
    amount: Decimal
    status: PaymentStatus
    provider_reference: str | None
    created_at: datetime

    @classmethod
    def from_model(cls, payment: Payment) -> "PaymentRecordResponse":
        """Build response schema from eager-loaded Payment ORM object."""
        return cls(
            id=payment.id,
            student_id=payment.student_id,
            student_roll_number=payment.student.roll_number,
            student_name=payment.student.name,
            meal_session_id=payment.meal_session_id,
            meal_date=payment.meal_session.date,
            meal_type=payment.meal_session.meal_type,
            amount=payment.amount,
            status=payment.status,
            provider_reference=payment.provider_reference,
            created_at=payment.created_at,
        )


class PaymentReceiptResponse(BaseModel):
    """Formatted receipt details for a day-scholar meal payment."""

    receipt_number: str
    payment_id: uuid.UUID
    student_roll_number: str
    student_name: str
    meal_date: dt_date
    meal_type: MealType
    amount: Decimal
    currency: str = "INR"
    status: PaymentStatus
    provider_reference: str | None
    created_at: datetime
