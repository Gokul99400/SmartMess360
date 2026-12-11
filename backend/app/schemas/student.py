"""Pydantic schemas for Admin Student Management and CSV bulk import."""

from datetime import datetime
import uuid

from pydantic import BaseModel, Field, field_validator

from app.models.enums import StudentCategory
from app.models.student import Student


def _strip_required(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be blank")
    return cleaned


class StudentCreate(BaseModel):
    """Request payload for creating a student record."""

    roll_number: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=150)
    department: str = Field(..., min_length=1, max_length=100)
    year: int = Field(..., ge=1, le=6)
    category: StudentCategory
    barcode: str | None = Field(default=None, max_length=128)

    @field_validator("roll_number")
    @classmethod
    def normalize_roll_number(cls, value: str) -> str:
        """Trim whitespace and normalize roll number to uppercase."""
        return _strip_required(value, "roll_number").upper()

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        """Trim surrounding whitespace from name."""
        return _strip_required(value, "name")

    @field_validator("department")
    @classmethod
    def normalize_department(cls, value: str) -> str:
        """Trim surrounding whitespace from department."""
        return _strip_required(value, "department")

    @field_validator("barcode")
    @classmethod
    def validate_barcode(cls, value: str | None) -> str | None:
        """Trim whitespace only (preserving case & leading zeros); reject blank."""
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("barcode must not be empty")
        return trimmed


class StudentUpdate(BaseModel):
    """Request payload for updating student profile, status, or barcode."""

    name: str | None = Field(default=None, min_length=1, max_length=150)
    department: str | None = Field(default=None, min_length=1, max_length=100)
    year: int | None = Field(default=None, ge=1, le=6)
    category: StudentCategory | None = None
    barcode: str | None = Field(default=None, max_length=128)
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "name")

    @field_validator("department")
    @classmethod
    def normalize_department(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "department")

    @field_validator("barcode")
    @classmethod
    def validate_barcode(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("barcode must not be empty")
        return trimmed


class StudentResponse(BaseModel):
    """Public student record (never exposes raw barcode or barcode_hash)."""

    id: uuid.UUID
    roll_number: str
    name: str
    department: str
    year: int
    category: StudentCategory
    has_barcode: bool
    is_active: bool
    created_at: datetime

    @classmethod
    def from_model(cls, student: Student) -> "StudentResponse":
        """Build response schema from ORM Student model."""
        return cls(
            id=student.id,
            roll_number=student.roll_number,
            name=student.name,
            department=student.department,
            year=student.year,
            category=student.category,
            has_barcode=student.barcode_hash is not None,
            is_active=student.is_active,
            created_at=student.created_at,
        )


class StudentListResponse(BaseModel):
    """Paginated student listing response."""

    items: list[StudentResponse]
    total: int


class CsvImportErrorItem(BaseModel):
    """Row-level error entry produced during CSV bulk import."""

    row: int
    roll_number: str
    reason: str


class CsvImportResponse(BaseModel):
    """Structured summary of a bulk CSV student import."""

    imported_count: int
    failed_count: int
    errors: list[CsvImportErrorItem]
