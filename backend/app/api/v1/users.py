"""Admin-guarded user & staff management endpoints (/api/v1/users)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password, require_roles
from app.database import get_db
from app.models.enums import UserRole
from app.models.user import AuditLog, User
from app.schemas.auth import StaffCreateRequest, UserRead

router = APIRouter(prefix="/users", tags=["Users"])


@router.post(
    "/staff",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
)
def create_staff_account(
    payload: StaffCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    current_admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
) -> UserRead:
    """Create a STAFF or ADMIN account (ADMIN-only) and record an audit log."""
    existing = db.scalar(select(User).where(User.username == payload.username))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Username '{payload.username}' is already taken",
        )

    new_user = User(
        username=payload.username,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(new_user)
    db.flush()

    audit_entry = AuditLog(
        user_id=current_admin.id,
        action="CREATE_STAFF_ACCOUNT",
        details=(
            f"Admin '{current_admin.username}' created {payload.role.value} "
            f"account '{new_user.username}' (id={new_user.id})"
        ),
    )
    db.add(audit_entry)
    db.commit()
    db.refresh(new_user)
    return UserRead.model_validate(new_user)


@router.get("", response_model=list[UserRead])
def list_staff_accounts(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
) -> list[UserRead]:
    """List all STAFF and ADMIN accounts (ADMIN-only)."""
    users = db.scalars(
        select(User)
        .where(User.role.in_([UserRole.ADMIN, UserRole.STAFF]))
        .order_by(User.created_at.desc())
    ).all()
    return [UserRead.model_validate(user) for user in users]
