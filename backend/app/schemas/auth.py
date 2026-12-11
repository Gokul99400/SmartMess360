"""Pydantic request and response schemas for authentication and users."""

from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import UserRole


class LoginRequest(BaseModel):
    """Credentials payload for user login."""

    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def strip_username(cls, value: str) -> str:
        """Trim surrounding whitespace from username."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Username must not be blank")
        return cleaned


class UserRead(BaseModel):
    """Public user profile returned by auth and user endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    """JWT bearer token response paired with the authenticated user."""

    access_token: str
    token_type: str = "bearer"
    user: UserRead


class StaffCreateRequest(BaseModel):
    """Admin-only payload to provision a STAFF or ADMIN account."""

    username: str = Field(..., min_length=3, max_length=64)
    full_name: str = Field(..., min_length=2, max_length=150)
    password: str = Field(..., min_length=8, max_length=128)
    role: Literal[UserRole.ADMIN, UserRole.STAFF] = UserRole.STAFF

    @field_validator("username", "full_name")
    @classmethod
    def strip_text(cls, value: str) -> str:
        """Trim surrounding whitespace and reject blank strings."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank")
        return cleaned
