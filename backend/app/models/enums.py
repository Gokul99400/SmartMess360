"""Domain enums for Smart Mess 360 database models."""

from enum import Enum


class UserRole(str, Enum):
    """Supported application user roles."""

    ADMIN = "ADMIN"
    STAFF = "STAFF"
    STUDENT = "STUDENT"


class StudentCategory(str, Enum):
    """Student dining residency categories."""

    HOSTEL = "HOSTEL"
    DAY_SCHOLAR = "DAY_SCHOLAR"


class MealType(str, Enum):
    """Daily mess meal sessions."""

    BREAKFAST = "BREAKFAST"
    LUNCH = "LUNCH"
    DINNER = "DINNER"


class PaymentStatus(str, Enum):
    """Day-scholar meal payment lifecycle states."""

    PENDING = "PENDING"
    PAID = "PAID"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"


class AttendanceDirection(str, Enum):
    """Gate scan direction."""

    ENTRY = "ENTRY"
    EXIT = "EXIT"


class AttendanceResult(str, Enum):
    """Gate scan verification decision."""

    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class QueueTokenStatus(str, Enum):
    """Dining queue token states."""

    WAITING = "WAITING"
    CALLED = "CALLED"
    SERVED = "SERVED"
    CANCELLED = "CANCELLED"
