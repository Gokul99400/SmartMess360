"""Tests for Argon2 auth, JWT validation, /auth/me, and RBAC user management."""

from datetime import timedelta
import os
from pathlib import Path
import sys
import uuid

from dotenv import load_dotenv
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete, select

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(BACKEND_DIR.parent / ".env")

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://smartmess:test_only@localhost:5440/smartmess360",
)
os.environ.setdefault("JWT_SECRET", "test-only-jwt-secret")
os.environ.setdefault("BARCODE_PEPPER", "test-only-barcode-pepper")
os.environ.setdefault("FRONTEND_URL", "http://localhost:5500")

from app.core.security import create_access_token, hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.user import AuditLog, User  # noqa: E402

client = TestClient(app)


@pytest.fixture()
def seeded_test_users():
    """Create isolated ADMIN, STAFF, and STUDENT users and clean them up afterwards."""
    suffix = uuid.uuid4().hex[:8]
    created_usernames = [
        f"pytest_admin_{suffix}",
        f"pytest_staff_{suffix}",
        f"pytest_student_{suffix}",
    ]
    password = "TestPass@123"
    extra_usernames: list[str] = []

    with SessionLocal() as db:
        admin = User(
            username=created_usernames[0],
            full_name="Pytest Admin",
            password_hash=hash_password(password),
            role=UserRole.ADMIN,
            is_active=True,
        )
        staff = User(
            username=created_usernames[1],
            full_name="Pytest Staff",
            password_hash=hash_password(password),
            role=UserRole.STAFF,
            is_active=True,
        )
        student = User(
            username=created_usernames[2],
            full_name="Pytest Student",
            password_hash=hash_password(password),
            role=UserRole.STUDENT,
            is_active=True,
        )
        db.add_all([admin, staff, student])
        db.commit()
        for user in (admin, staff, student):
            db.refresh(user)

        yield {
            "password": password,
            "admin": admin,
            "staff": staff,
            "student": student,
            "register_cleanup": extra_usernames.append,
        }

    all_usernames = [*created_usernames, *extra_usernames]
    with SessionLocal() as db:
        user_ids = list(
            db.scalars(select(User.id).where(User.username.in_(all_usernames))).all()
        )
        if user_ids:
            db.execute(delete(AuditLog).where(AuditLog.user_id.in_(user_ids)))
            db.execute(delete(User).where(User.id.in_(user_ids)))
            db.commit()


def _login(username: str, password: str) -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def test_login_success_and_invalid_password(seeded_test_users) -> None:
    """Valid credentials return JWT + user; wrong password returns HTTP 401."""
    admin = seeded_test_users["admin"]
    password = seeded_test_users["password"]

    ok_resp = client.post(
        "/api/v1/auth/login",
        json={"username": admin.username, "password": password},
    )
    assert ok_resp.status_code == 200
    body = ok_resp.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["user"]["username"] == admin.username
    assert body["user"]["role"] == "ADMIN"
    assert "password_hash" not in body["user"]

    bad_resp = client.post(
        "/api/v1/auth/login",
        json={"username": admin.username, "password": "WrongPassword!"},
    )
    assert bad_resp.status_code == 401


def test_auth_me_valid_missing_and_expired_token(seeded_test_users) -> None:
    """GET /api/v1/auth/me validates bearer JWT and rejects missing/expired tokens."""
    staff = seeded_test_users["staff"]
    token = _login(staff.username, seeded_test_users["password"])

    me_ok = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_ok.status_code == 200
    assert me_ok.json()["username"] == staff.username
    assert me_ok.json()["role"] == "STAFF"

    me_missing = client.get("/api/v1/auth/me")
    assert me_missing.status_code == 401

    expired_token = create_access_token(
        subject=str(staff.id),
        role=staff.role.value,
        expires_delta=timedelta(minutes=-5),
    )
    me_expired = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert me_expired.status_code == 401


def test_create_staff_rbac_enforcement_and_audit_log(seeded_test_users) -> None:
    """STAFF and STUDENT get HTTP 403; ADMIN gets HTTP 201 with audit log."""
    password = seeded_test_users["password"]
    admin = seeded_test_users["admin"]
    staff = seeded_test_users["staff"]
    student = seeded_test_users["student"]

    new_staff_username = f"pytest_new_staff_{uuid.uuid4().hex[:6]}"
    seeded_test_users["register_cleanup"](new_staff_username)

    payload = {
        "username": new_staff_username,
        "full_name": "Created Staff Member",
        "password": "NewStaff@123",
        "role": "STAFF",
    }

    for non_admin in (staff, student):
        non_admin_token = _login(non_admin.username, password)
        forbidden = client.post(
            "/api/v1/users/staff",
            json=payload,
            headers={"Authorization": f"Bearer {non_admin_token}"},
        )
        assert forbidden.status_code == 403

        list_forbidden = client.get(
            "/api/v1/users",
            headers={"Authorization": f"Bearer {non_admin_token}"},
        )
        assert list_forbidden.status_code == 403

    admin_token = _login(admin.username, password)
    created = client.post(
        "/api/v1/users/staff",
        json=payload,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert created.status_code == 201
    created_data = created.json()
    assert created_data["username"] == new_staff_username
    assert created_data["role"] == "STAFF"

    # Confirm admin can list staff accounts and audit log was recorded.
    listed = client.get(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert listed.status_code == 200
    assert any(u["username"] == new_staff_username for u in listed.json())

    with SessionLocal() as db:
        audit = db.scalar(
            select(AuditLog).where(
                AuditLog.user_id == admin.id,
                AuditLog.action == "CREATE_STAFF_ACCOUNT",
            )
        )
        assert audit is not None
        assert new_staff_username in (audit.details or "")
