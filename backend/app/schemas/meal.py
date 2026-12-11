"""Pydantic schemas for Meal Sessions and Hostel Meal Plans / Entitlements."""

from datetime import date as dt_date, datetime, time as dt_time
from decimal import Decimal
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import MealType
from app.models.student import MealPlan


class MealSessionCreate(BaseModel):
    """Request payload for creating a date-specific meal session."""

    date: dt_date
    meal_type: MealType
    start_time: dt_time
    end_time: dt_time
    day_scholar_price: Decimal = Field(..., gt=0, max_digits=10, decimal_places=2)
    capacity: int = Field(..., gt=0)
    is_open: bool = True

    @model_validator(mode="after")
    def validate_time_window(self) -> "MealSessionCreate":
        """Ensure session end_time is strictly after start_time."""
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class MealSessionUpdate(BaseModel):
    """Request payload for updating meal session timing, pricing, or state."""

    start_time: dt_time | None = None
    end_time: dt_time | None = None
    day_scholar_price: Decimal | None = Field(
        default=None, gt=0, max_digits=10, decimal_places=2
    )
    capacity: int | None = Field(default=None, gt=0)
    is_open: bool | None = None

    @model_validator(mode="after")
    def validate_time_window(self) -> "MealSessionUpdate":
        """If both times are supplied, ensure end_time is strictly after start_time."""
        if (
            self.start_time is not None
            and self.end_time is not None
            and self.end_time <= self.start_time
        ):
            raise ValueError("end_time must be after start_time")
        return self


class MealSessionResponse(BaseModel):
    """Public representation of a meal session."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    date: dt_date
    meal_type: MealType
    start_time: dt_time
    end_time: dt_time
    day_scholar_price: Decimal
    capacity: int
    is_open: bool
    created_at: datetime


class MealPlanCreate(BaseModel):
    """Request payload for assigning a hostel student meal plan."""

    student_id: uuid.UUID
    valid_from: dt_date
    valid_to: dt_date
    breakfast: bool = True
    lunch: bool = True
    dinner: bool = True
    is_active: bool = True

    @model_validator(mode="after")
    def validate_date_range(self) -> "MealPlanCreate":
        """Ensure valid_to is on or after valid_from."""
        if self.valid_to < self.valid_from:
            raise ValueError("valid_to must be on or after valid_from")
        return self


class MealPlanUpdate(BaseModel):
    """Request payload for updating or deactivating a hostel meal plan."""

    valid_from: dt_date | None = None
    valid_to: dt_date | None = None
    breakfast: bool | None = None
    lunch: bool | None = None
    dinner: bool | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_date_range(self) -> "MealPlanUpdate":
        """If both dates are supplied, ensure valid_to is on or after valid_from."""
        if (
            self.valid_from is not None
            and self.valid_to is not None
            and self.valid_to < self.valid_from
        ):
            raise ValueError("valid_to must be on or after valid_from")
        return self


class MealPlanResponse(BaseModel):
    """Hostel meal plan with associated student roll number and name."""

    id: uuid.UUID
    student_id: uuid.UUID
    student_roll_number: str
    student_name: str
    valid_from: dt_date
    valid_to: dt_date
    breakfast: bool
    lunch: bool
    dinner: bool
    is_active: bool

    @classmethod
    def from_model(cls, plan: MealPlan) -> "MealPlanResponse":
        """Build response schema from ORM MealPlan with eager-loaded student."""
        return cls(
            id=plan.id,
            student_id=plan.student_id,
            student_roll_number=plan.student.roll_number,
            student_name=plan.student.name,
            valid_from=plan.valid_from,
            valid_to=plan.valid_to,
            breakfast=plan.breakfast,
            lunch=plan.lunch,
            dinner=plan.dinner,
            is_active=plan.is_active,
        )
