"""Pydantic schemas for gate barcode scanning and live occupancy."""

from datetime import datetime
import uuid

from pydantic import BaseModel, Field, field_validator

from app.models.enums import AttendanceDirection, AttendanceResult, StudentCategory


class ScanProcessRequest(BaseModel):
    """Gate barcode scan payload submitted by staff/admin."""

    barcode_value: str = Field(..., min_length=1, max_length=128)
    meal_session_id: uuid.UUID
    direction: AttendanceDirection
    device_request_id: str | None = Field(default=None, max_length=128)

    @field_validator("barcode_value")
    @classmethod
    def trim_outer_whitespace(cls, value: str) -> str:
        """Trim outer whitespace only; preserve exact case and leading zeros."""
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("barcode_value must not be empty")
        return trimmed


class ScanProcessResponse(BaseModel):
    """Structured scan decision returned to the gate scanner UI."""

    result: AttendanceResult
    reason_code: str
    student_display: str | None = None
    category: StudentCategory | None = None
    direction: AttendanceDirection
    occupancy: int
    capacity: int
    message: str


class RecentScanEvent(BaseModel):
    """Summary of a recent gate scan event for the occupancy feed."""

    id: uuid.UUID
    student_display: str | None = None
    direction: AttendanceDirection
    result: AttendanceResult
    reason: str | None = None
    timestamp: datetime


class OccupancyResponse(BaseModel):
    """Live dining hall occupancy and recent gate events for a meal session."""

    meal_session_id: uuid.UUID
    occupancy: int
    capacity: int
    available: int
    recent_events: list[RecentScanEvent]
