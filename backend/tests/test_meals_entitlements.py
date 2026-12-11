"""Tests for Meal Sessions, Hostel Meal Plans, check_hostel_entitlement, and RBAC."""

from datetime import date, timedelta
import os
from pathlib import Path
import random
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

from app.core.security import hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.enums import MealType, StudentCategory, UserRole  # noqa: E402
from app.models.meal import MealSession  # noqa: E402
from app.models.student import MealPlan, Student  # noqa: E402
from app.models.user import AuditLog, User  # noqa: E402
from app.services.meal_service import check_hostel_entitlement  # noqa: E402

client = TestClient(app)


@pytest.fixture()
def meal_test_context():
    """Create isolated users, students, and unique test dates with full cleanup."""
    suffix = uuid.uuid4().hex[:8]
    admin_username = f"pytest_meal_admin_{suffix}"
    staff_username = f"pytest_meal_staff_{suffix}"
    password = "TestPass@123"
    base_date = date(2090, 1, 1) + timedelta(days=random.randint(0, 3000))

    created_session_ids: list[uuid.UUID] = []
    created_plan_ids: list[uuid.UUID] = []

    with SessionLocal() as db:
        admin = User(
            username=admin_username,
            full_name="Pytest Meal Admin",
            password_hash=hash_password(password),
            role=UserRole.ADMIN,
            is_active=True,
        )
        staff = User(
            username=staff_username,
            full_name="Pytest Meal Staff",
            password_hash=hash_password(password),
            role=UserRole.STAFF,
            is_active=True,
        )
        hostel_student = Student(
            roll_number=f"PMH{suffix.upper()}",
            name="Hostel Student",
            department="CSE",
            year=2,
            category=StudentCategory.HOSTEL,
            is_active=True,
        )
        day_student = Student(
            roll_number=f"PMD{suffix.upper()}",
            name="Day Scholar Student",
            department="ECE",
            year=3,
            category=StudentCategory.DAY_SCHOLAR,
            is_active=True,
        )
        inactive_hostel = Student(
            roll_number=f"PMI{suffix.upper()}",
            name="Inactive Hostel Student",
            department="MECH",
            year=4,
            category=StudentCategory.HOSTEL,
            is_active=False,
        )
        db.add_all([admin, staff, hostel_student, day_student, inactive_hostel])
        db.commit()
        for obj in (admin, staff, hostel_student, day_student, inactive_hostel):
            db.refresh(obj)

    admin_token = client.post(
        "/api/v1/auth/login",
        json={"username": admin_username, "password": password},
    ).json()["access_token"]
    staff_token = client.post(
        "/api/v1/auth/login",
        json={"username": staff_username, "password": password},
    ).json()["access_token"]

    yield {
        "base_date": base_date,
        "admin_headers": {"Authorization": f"Bearer {admin_token}"},
        "staff_headers": {"Authorization": f"Bearer {staff_token}"},
        "hostel_student_id": hostel_student.id,
        "day_student_id": day_student.id,
        "inactive_hostel_id": inactive_hostel.id,
        "track_session": created_session_ids.append,
        "track_plan": created_plan_ids.append,
    }

    with SessionLocal() as db:
        if created_plan_ids:
            db.execute(delete(MealPlan).where(MealPlan.id.in_(created_plan_ids)))
        db.execute(
            delete(MealPlan).where(
                MealPlan.student_id.in_(
                    [hostel_student.id, day_student.id, inactive_hostel.id]
                )
            )
        )
        if created_session_ids:
            db.execute(
                delete(MealSession).where(MealSession.id.in_(created_session_ids))
            )
        db.execute(
            delete(Student).where(
                Student.id.in_(
                    [hostel_student.id, day_student.id, inactive_hostel.id]
                )
            )
        )
        user_ids = list(
            db.scalars(
                select(User.id).where(User.username.in_([admin_username, staff_username]))
            ).all()
        )
        if user_ids:
            db.execute(delete(AuditLog).where(AuditLog.user_id.in_(user_ids)))
            db.execute(delete(User).where(User.id.in_(user_ids)))
        db.commit()


def test_create_meal_sessions_duplicate_and_invalid_window(
    meal_test_context,
) -> None:
    """Create B/L/D sessions, reject duplicate (date, meal_type) 409 and invalid window 422."""
    ctx = meal_test_context
    d = ctx["base_date"].isoformat()

    specs = [
        ("BREAKFAST", "07:30:00", "09:30:00", "40.00", 120),
        ("LUNCH", "12:30:00", "14:30:00", "65.00", 200),
        ("DINNER", "19:30:00", "21:30:00", "60.00", 180),
    ]
    for meal_type, start, end, price, cap in specs:
        resp = client.post(
            "/api/v1/meals",
            headers=ctx["admin_headers"],
            json={
                "date": d,
                "meal_type": meal_type,
                "start_time": start,
                "end_time": end,
                "day_scholar_price": price,
                "capacity": cap,
                "is_open": True,
            },
        )
        assert resp.status_code == 201
        ctx["track_session"](uuid.UUID(resp.json()["id"]))

    dup = client.post(
        "/api/v1/meals",
        headers=ctx["admin_headers"],
        json={
            "date": d,
            "meal_type": "LUNCH",
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "day_scholar_price": "65.00",
            "capacity": 150,
            "is_open": True,
        },
    )
    assert dup.status_code == 409

    bad_window = client.post(
        "/api/v1/meals",
        headers=ctx["admin_headers"],
        json={
            "date": (ctx["base_date"] + timedelta(days=1)).isoformat(),
            "meal_type": "BREAKFAST",
            "start_time": "09:30:00",
            "end_time": "08:00:00",
            "day_scholar_price": "40.00",
            "capacity": 100,
            "is_open": True,
        },
    )
    assert bad_window.status_code == 422


def test_open_and_close_meal_session(meal_test_context) -> None:
    """PATCH /api/v1/meals/{id} toggles is_open and /meals/active reflects it."""
    ctx = meal_test_context
    d = ctx["base_date"].isoformat()

    created = client.post(
        "/api/v1/meals",
        headers=ctx["admin_headers"],
        json={
            "date": d,
            "meal_type": "LUNCH",
            "start_time": "12:30:00",
            "end_time": "14:30:00",
            "day_scholar_price": "60.00",
            "capacity": 150,
            "is_open": False,
        },
    )
    assert created.status_code == 201
    session_id = created.json()["id"]
    ctx["track_session"](uuid.UUID(session_id))

    active_before = client.get(
        "/api/v1/meals/active", headers=ctx["staff_headers"]
    ).json()
    assert all(item["id"] != session_id for item in active_before)

    opened = client.patch(
        f"/api/v1/meals/{session_id}",
        headers=ctx["admin_headers"],
        json={"is_open": True, "capacity": 175},
    )
    assert opened.status_code == 200
    assert opened.json()["is_open"] is True
    assert opened.json()["capacity"] == 175

    active_after = client.get(
        "/api/v1/meals/active", headers=ctx["staff_headers"]
    ).json()
    assert any(item["id"] == session_id for item in active_after)

    closed = client.patch(
        f"/api/v1/meals/{session_id}",
        headers=ctx["admin_headers"],
        json={"is_open": False},
    )
    assert closed.status_code == 200
    assert closed.json()["is_open"] is False


def test_hostel_meal_plan_and_entitlement_rules(meal_test_context) -> None:
    """check_hostel_entitlement approves valid meals and rejects excluded/expired/inactive."""
    ctx = meal_test_context
    d = ctx["base_date"]

    # Create Breakfast, Lunch, Dinner on base_date and Lunch on expired date.
    sessions_by_key: dict[str, uuid.UUID] = {}
    for key, s_date, m_type in (
        ("breakfast", d, "BREAKFAST"),
        ("lunch", d, "LUNCH"),
        ("dinner", d, "DINNER"),
        ("expired_lunch", d + timedelta(days=10), "LUNCH"),
    ):
        r = client.post(
            "/api/v1/meals",
            headers=ctx["admin_headers"],
            json={
                "date": s_date.isoformat(),
                "meal_type": m_type,
                "start_time": "08:00:00",
                "end_time": "10:00:00",
                "day_scholar_price": "50.00",
                "capacity": 100,
                "is_open": True,
            },
        )
        assert r.status_code == 201
        sid = uuid.UUID(r.json()["id"])
        sessions_by_key[key] = sid
        ctx["track_session"](sid)

    # Assign plan covering [d, d + 5] with Breakfast=True, Lunch=False, Dinner=True.
    plan_resp = client.post(
        "/api/v1/entitlements",
        headers=ctx["admin_headers"],
        json={
            "student_id": str(ctx["hostel_student_id"]),
            "valid_from": d.isoformat(),
            "valid_to": (d + timedelta(days=5)).isoformat(),
            "breakfast": True,
            "lunch": False,
            "dinner": True,
            "is_active": True,
        },
    )
    assert plan_resp.status_code == 201
    plan_id = uuid.UUID(plan_resp.json()["id"])
    ctx["track_plan"](plan_id)
    assert plan_resp.json()["student_roll_number"].startswith("PMH")

    with SessionLocal() as db:
        hostel_stu = db.scalar(
            select(Student).where(Student.id == ctx["hostel_student_id"])
        )
        day_stu = db.scalar(select(Student).where(Student.id == ctx["day_student_id"]))
        inactive_stu = db.scalar(
            select(Student).where(Student.id == ctx["inactive_hostel_id"])
        )
        breakfast_sess = db.scalar(
            select(MealSession).where(MealSession.id == sessions_by_key["breakfast"])
        )
        lunch_sess = db.scalar(
            select(MealSession).where(MealSession.id == sessions_by_key["lunch"])
        )
        expired_sess = db.scalar(
            select(MealSession).where(
                MealSession.id == sessions_by_key["expired_lunch"]
            )
        )

        assert check_hostel_entitlement(db, hostel_stu, breakfast_sess) == (
            True,
            "ENTITLED",
        )
        assert check_hostel_entitlement(db, hostel_stu, lunch_sess) == (
            False,
            "ENTITLEMENT_MISSING",
        )
        assert check_hostel_entitlement(db, hostel_stu, expired_sess) == (
            False,
            "ENTITLEMENT_MISSING",
        )
        assert check_hostel_entitlement(db, day_stu, breakfast_sess) == (
            False,
            "NOT_HOSTEL_STUDENT",
        )
        assert check_hostel_entitlement(db, inactive_stu, breakfast_sess) == (
            False,
            "STUDENT_INACTIVE",
        )

    # Deactivating the plan removes entitlement.
    deact = client.patch(
        f"/api/v1/entitlements/{plan_id}",
        headers=ctx["admin_headers"],
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    with SessionLocal() as db:
        hostel_stu = db.scalar(
            select(Student).where(Student.id == ctx["hostel_student_id"])
        )
        breakfast_sess = db.scalar(
            select(MealSession).where(MealSession.id == sessions_by_key["breakfast"])
        )
        assert check_hostel_entitlement(db, hostel_stu, breakfast_sess) == (
            False,
            "ENTITLEMENT_MISSING",
        )


def test_reject_meal_plan_for_day_scholar_and_inactive_student(
    meal_test_context,
) -> None:
    """DAY_SCHOLAR and inactive students are rejected with HTTP 400."""
    ctx = meal_test_context
    d = ctx["base_date"].isoformat()

    day_resp = client.post(
        "/api/v1/entitlements",
        headers=ctx["admin_headers"],
        json={
            "student_id": str(ctx["day_student_id"]),
            "valid_from": d,
            "valid_to": d,
            "breakfast": True,
            "lunch": True,
            "dinner": True,
        },
    )
    assert day_resp.status_code == 400

    inactive_resp = client.post(
        "/api/v1/entitlements",
        headers=ctx["admin_headers"],
        json={
            "student_id": str(ctx["inactive_hostel_id"]),
            "valid_from": d,
            "valid_to": d,
            "breakfast": True,
            "lunch": True,
            "dinner": True,
        },
    )
    assert inactive_resp.status_code == 400


def test_staff_rbac_on_meals_and_entitlements(meal_test_context) -> None:
    """STAFF can read /meals and /meals/active (200) but gets 403 on mutations/entitlements."""
    ctx = meal_test_context
    d = ctx["base_date"].isoformat()

    assert (
        client.get("/api/v1/meals/active", headers=ctx["staff_headers"]).status_code
        == 200
    )
    assert (
        client.get("/api/v1/meals", headers=ctx["staff_headers"]).status_code == 200
    )

    assert (
        client.post(
            "/api/v1/meals",
            headers=ctx["staff_headers"],
            json={
                "date": d,
                "meal_type": "BREAKFAST",
                "start_time": "07:30:00",
                "end_time": "09:30:00",
                "day_scholar_price": "40.00",
                "capacity": 100,
                "is_open": True,
            },
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/meals/{uuid.uuid4()}",
            headers=ctx["staff_headers"],
            json={"is_open": False},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/entitlements",
            headers=ctx["staff_headers"],
            json={
                "student_id": str(ctx["hostel_student_id"]),
                "valid_from": d,
                "valid_to": d,
                "breakfast": True,
                "lunch": True,
                "dinner": True,
            },
        ).status_code
        == 403
    )
    assert (
        client.get("/api/v1/entitlements", headers=ctx["staff_headers"]).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/entitlements/{uuid.uuid4()}",
            headers=ctx["staff_headers"],
            json={"is_active": False},
        ).status_code
        == 403
    )
