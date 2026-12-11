"""Meal sessions, payments, visits, attendance, queue tokens, and waste models."""

from datetime import date, datetime, time
from decimal import Decimal
import uuid

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import (
    AttendanceDirection,
    AttendanceResult,
    MealType,
    PaymentStatus,
    QueueTokenStatus,
)
from app.models.user import utc_now


class MealSession(Base):
    """Scheduled dining session (Breakfast, Lunch, or Dinner)."""

    __tablename__ = "meal_sessions"
    __table_args__ = (
        UniqueConstraint("date", "meal_type", name="uq_meal_sessions_date_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    meal_type: Mapped[MealType] = mapped_column(
        Enum(MealType, name="meal_type", native_enum=False, length=32),
        nullable=False,
    )
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    day_scholar_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    is_open: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )


class Payment(Base):
    """Day-scholar payment record for a meal session."""

    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("students.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    meal_session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("meal_sessions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="payment_status", native_enum=False, length=32),
        nullable=False,
        default=PaymentStatus.PENDING,
    )
    provider_reference: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    student = relationship("Student")
    meal_session = relationship("MealSession")


class MealVisit(Base):
    """Active/completed dining hall visit per student and meal session."""

    __tablename__ = "meal_visits"
    __table_args__ = (
        # Allow at most one open visit (exit_time IS NULL) per student per meal session.
        Index(
            "uq_meal_visits_open_session",
            "student_id",
            "meal_session_id",
            unique=True,
            postgresql_where=text("exit_time IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("students.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    meal_session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("meal_sessions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    entry_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    exit_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    student = relationship("Student")
    meal_session = relationship("MealSession")


class AttendanceEvent(Base):
    """Entry/exit barcode scan event log (including rejected/unknown scans)."""

    __tablename__ = "attendance_events"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    student_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("students.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    meal_session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("meal_sessions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    direction: Mapped[AttendanceDirection] = mapped_column(
        Enum(
            AttendanceDirection,
            name="attendance_direction",
            native_enum=False,
            length=16,
        ),
        nullable=False,
    )
    result: Mapped[AttendanceResult] = mapped_column(
        Enum(AttendanceResult, name="attendance_result", native_enum=False, length=16),
        nullable=False,
    )
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    student = relationship("Student")
    meal_session = relationship("MealSession")


class QueueToken(Base):
    """Virtual queue token issued when dining capacity is full."""

    __tablename__ = "queue_tokens"
    __table_args__ = (
        UniqueConstraint(
            "meal_session_id",
            "token_number",
            name="uq_queue_tokens_session_number",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("students.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    meal_session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("meal_sessions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    token_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[QueueTokenStatus] = mapped_column(
        Enum(QueueTokenStatus, name="queue_token_status", native_enum=False, length=24),
        nullable=False,
        default=QueueTokenStatus.WAITING,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    student = relationship("Student")
    meal_session = relationship("MealSession")


class FoodWaste(Base):
    """Post-session food waste measurement recorded by staff/admin."""

    __tablename__ = "food_waste"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    meal_session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("meal_sessions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    waste_kg: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    meal_session = relationship("MealSession")
    recorder = relationship("User")
