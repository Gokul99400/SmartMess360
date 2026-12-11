"""Idempotent CLI seed script for initial Admin and Staff accounts.

Run from SmartMess360/backend:
    python -m app.seed
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.database import SessionLocal
from app.models.enums import UserRole
from app.models.user import AuditLog, User

DEFAULT_SEED_USERS = (
    {
        "username": "admin",
        "full_name": "Mess Administrator",
        "password": "Admin@12345",
        "role": UserRole.ADMIN,
    },
    {
        "username": "staff1",
        "full_name": "Mess Staff One",
        "password": "Staff@12345",
        "role": UserRole.STAFF,
    },
)


def seed_initial_users(db: Session) -> dict[str, str]:
    """Create default admin and staff users if they do not already exist."""
    outcomes: dict[str, str] = {}

    for spec in DEFAULT_SEED_USERS:
        existing = db.scalar(select(User).where(User.username == spec["username"]))
        if existing is not None:
            outcomes[spec["username"]] = "exists"
            continue

        user = User(
            username=spec["username"],
            full_name=spec["full_name"],
            password_hash=hash_password(spec["password"]),
            role=spec["role"],
            is_active=True,
        )
        db.add(user)
        db.flush()
        db.add(
            AuditLog(
                user_id=user.id,
                action="SEED_USER",
                details=f"Seeded default {spec['role'].value} account '{spec['username']}'",
            )
        )
        outcomes[spec["username"]] = "created"

    db.commit()
    return outcomes


def main() -> None:
    """CLI entrypoint."""
    with SessionLocal() as db:
        results = seed_initial_users(db)

    for username, status in results.items():
        print(f"[seed] user '{username}': {status}")


if __name__ == "__main__":
    main()
