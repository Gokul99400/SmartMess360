"""Tests for Stage 5 barcode scanning, ENTRY/EXIT visits, capacity, and occupancy."""

from datetime import date, time, timedelta
from decimal import Decimal
import os
from pathlib import Path
import random
import sys
import uuid

from dotenv import load_dotenv
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete, func, select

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

from app.core.security import hash_barcode, hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.enums import (  # noqa: E402
    MealType,
    PaymentStatus,
    StudentCategory,
    UserRole,
)
from app.models.meal import (  # noqa: E402
    AttendanceEvent,
    MealSession,
    MealVisit,
    Payment,
)
from app.models.student import MealPlan, Student  # noqa: E402
from app.models.user import AuditLog, User  # noqa: E402

client = TestClient(app)


@pytest.fixture()
def scan_ctx():
    """Create isolated users, students, meal sessions, and plans with clean teardown."""
    suffix = uuid.uuid4().hex[:8]
    staff_username = f"pytest_scan_staff_{suffix}"
    student_username = f"pytest_scan_stu_{suffix}"
    password = "TestPass@123"
    session_date = date(2091, 1, 1) + timedelta(days=random.randint(0, 3000))

    # Include a leading-zero barcode to prove preservation across scan workflow.
    bc_hostel_ok = f"001245{suffix}"
    bc_hostel_no_plan = f"009901{suffix}"
    bc_day_scholar = f"008801{suffix}"
    bc_inactive = f"007701{suffix}"

    with SessionLocal() as db:
        staff = User(
            username=staff_username,
            full_name="Pytest Scan Staff",
            password_hash=hash_password(password),
            role=UserRole.STAFF,
            is_active=True,
        )
        student_user = User(
            username=student_username,
            full_name="Pytest Scan Student User",
            password_hash=hash_password(password),
            role=UserRole.STUDENT,
            is_active=True,
        )
        s_hostel_ok = Student(
            roll_number=f"PSH1_{suffix.upper()}",
            name="Hostel Valid",
            department="CSE",
            year=2,
            category=StudentCategory.HOSTEL,
            barcode_hash=hash_barcode(bc_hostel_ok),
            is_active=True,
        )
        s_hostel_no_plan = Student(
            roll_number=f"PSH2_{suffix.upper()}",
            name="Hostel NoPlan",
            department="CSE",
            year=2,
            category=StudentCategory.HOSTEL,
            barcode_hash=hash_barcode(bc_hostel_no_plan),
            is_active=True,
        )
        s_day = Student(
            roll_number=f"PSD1_{suffix.upper()}",
            name="Day Scholar",
            department="ECE",
            year=3,
            category=StudentCategory.DAY_SCHOLAR,
            barcode_hash=hash_barcode(bc_day_scholar),
            is_active=True,
        )
        s_inactive = Student(
            roll_number=f"PSI1_{suffix.upper()}",
            name="Inactive Student",
            department="MECH",
            year=4,
            category=StudentCategory.HOSTEL,
            barcode_hash=hash_barcode(bc_inactive),
            is_active=False,
        )
        open_session = MealSession(
            date=session_date,
            meal_type=MealType.LUNCH,
            start_time=time(12, 0),
            end_time=time(14, 0),
            day_scholar_price=Decimal("60.00"),
            capacity=2,
            is_open=True,
        )
        closed_session = MealSession(
            date=session_date,
            meal_type=MealType.DINNER,
            start_time=time(19, 30),
            end_time=time(21, 30),
            day_scholar_price=Decimal("60.00"),
            capacity=50,
            is_open=False,
        )
        db.add_all(
            [
                staff,
                student_user,
                s_hostel_ok,
                s_hostel_no_plan,
                s_day,
                s_inactive,
                open_session,
                closed_session,
            ]
        )
        db.flush()

        valid_plan = MealPlan(
            student_id=s_hostel_ok.id,
            valid_from=session_date - timedelta(days=1),
            valid_to=session_date + timedelta(days=1),
            breakfast=True,
            lunch=True,
            dinner=True,
            is_active=True,
        )
        expired_plan = MealPlan(
            student_id=s_hostel_no_plan.id,
            valid_from=session_date - timedelta(days=10),
            valid_to=session_date - timedelta(days=5),
            breakfast=True,
            lunch=True,
            dinner=True,
            is_active=True,
        )
        db.add_all([valid_plan, expired_plan])
        db.commit()

        student_ids = [s_hostel_ok.id, s_hostel_no_plan.id, s_day.id, s_inactive.id]
        session_ids = [open_session.id, closed_session.id]
        open_session_id = open_session.id
        closed_session_id = closed_session.id
        day_student_id = s_day.id

    staff_token = client.post(
        "/api/v1/auth/login",
        json={"username": staff_username, "password": password},
    ).json()["access_token"]
    student_token = client.post(
        "/api/v1/auth/login",
        json={"username": student_username, "password": password},
    ).json()["access_token"]

    yield {
        "suffix": suffix,
        "staff_headers": {"Authorization": f"Bearer {staff_token}"},
        "student_headers": {"Authorization": f"Bearer {student_token}"},
        "open_session_id": open_session_id,
        "closed_session_id": closed_session_id,
        "day_student_id": day_student_id,
        "bc_hostel_ok": bc_hostel_ok,
        "bc_hostel_no_plan": bc_hostel_no_plan,
        "bc_day_scholar": bc_day_scholar,
        "bc_inactive": bc_inactive,
    }

    with SessionLocal() as db:
        db.execute(
            delete(AttendanceEvent).where(
                AttendanceEvent.meal_session_id.in_(session_ids)
            )
        )
        db.execute(
            delete(MealVisit).where(MealVisit.meal_session_id.in_(session_ids))
        )
        db.execute(delete(Payment).where(Payment.meal_session_id.in_(session_ids)))
        db.execute(delete(MealPlan).where(MealPlan.student_id.in_(student_ids)))
        db.execute(delete(MealSession).where(MealSession.id.in_(session_ids)))
        db.execute(delete(Student).where(Student.id.in_(student_ids)))
        user_ids = list(
            db.scalars(
                select(User.id).where(
                    User.username.in_([staff_username, student_username])
                )
            ).all()
        )
        if user_ids:
            db.execute(delete(AuditLog).where(AuditLog.user_id.in_(user_ids)))
            db.execute(delete(User).where(User.id.in_(user_ids)))
        db.commit()


def _scan(headers: dict[str, str], session_id: uuid.UUID, barcode: str, direction: str):
    return client.post(
        "/api/v1/scans/process",
        headers=headers,
        json={
            "barcode_value": barcode,
            "meal_session_id": str(session_id),
            "direction": direction,
            "device_request_id": f"pytest-{uuid.uuid4().hex[:6]}",
        },
    )


def test_hostel_entry_duplicate_and_exit_lifecycle(scan_ctx) -> None:
    """Hostel ENTRY -> APPROVED (occ=1), duplicate -> REJECTED, EXIT -> APPROVED (occ=0)."""
    ctx = scan_ctx
    sid = ctx["open_session_id"]

    # Leading-zero barcode with outer whitespace must match and succeed.
    entry_ok = _scan(ctx["staff_headers"], sid, f"  {ctx['bc_hostel_ok']}  ", "ENTRY")
    assert entry_ok.status_code == 200
    body = entry_ok.json()
    assert body["result"] == "APPROVED"
    assert body["reason_code"] == "OK"
    assert body["category"] == "HOSTEL"
    assert body["direction"] == "ENTRY"
    assert body["occupancy"] == 1
    assert body["capacity"] == 2
    assert "Hostel Valid" in body["student_display"]

    # Stripping leading zeros must NOT match.
    wrong_no_zero = _scan(
        ctx["staff_headers"], sid, ctx["bc_hostel_ok"].lstrip("0"), "ENTRY"
    )
    assert wrong_no_zero.status_code == 200
    assert wrong_no_zero.json()["result"] == "REJECTED"
    assert wrong_no_zero.json()["reason_code"] == "STUDENT_NOT_FOUND"

    # Duplicate ENTRY for same session must be rejected without second open visit.
    dup = _scan(ctx["staff_headers"], sid, ctx["bc_hostel_ok"], "ENTRY")
    assert dup.status_code == 200
    assert dup.json()["result"] == "REJECTED"
    assert dup.json()["reason_code"] == "DUPLICATE_ENTRY"
    assert dup.json()["occupancy"] == 1

    with SessionLocal() as db:
        open_count = db.scalar(
            select(func.count(MealVisit.id)).where(
                MealVisit.meal_session_id == sid,
                MealVisit.exit_time.is_(None),
            )
        )
        assert open_count == 1

    # EXIT closes the open visit and decrements occupancy to 0.
    exit_ok = _scan(ctx["staff_headers"], sid, ctx["bc_hostel_ok"], "EXIT")
    assert exit_ok.status_code == 200
    assert exit_ok.json()["result"] == "APPROVED"
    assert exit_ok.json()["reason_code"] == "OK"
    assert exit_ok.json()["occupancy"] == 0

    # Second EXIT without an open visit must fail with NO_OPEN_VISIT.
    exit_again = _scan(ctx["staff_headers"], sid, ctx["bc_hostel_ok"], "EXIT")
    assert exit_again.status_code == 200
    assert exit_again.json()["result"] == "REJECTED"
    assert exit_again.json()["reason_code"] == "NO_OPEN_VISIT"


def test_hostel_missing_or_expired_entitlement_rejected(scan_ctx) -> None:
    """Hostel student with expired/missing meal plan is rejected with ENTITLEMENT_MISSING."""
    ctx = scan_ctx
    sid = ctx["open_session_id"]

    resp = _scan(ctx["staff_headers"], sid, ctx["bc_hostel_no_plan"], "ENTRY")
    assert resp.status_code == 200
    assert resp.json()["result"] == "REJECTED"
    assert resp.json()["reason_code"] == "ENTITLEMENT_MISSING"
    assert resp.json()["occupancy"] == 0


def test_day_scholar_payment_required_and_paid_entry_plus_capacity(scan_ctx) -> None:
    """DAY_SCHOLAR requires PAID payment; capacity limit blocks entry when full."""
    ctx = scan_ctx
    sid = ctx["open_session_id"]

    unpaid = _scan(ctx["staff_headers"], sid, ctx["bc_day_scholar"], "ENTRY")
    assert unpaid.status_code == 200
    assert unpaid.json()["result"] == "REJECTED"
    assert unpaid.json()["reason_code"] == "PAYMENT_REQUIRED"

    # Insert a PAID record for this day scholar & meal session.
    with SessionLocal() as db:
        db.add(
            Payment(
                student_id=ctx["day_student_id"],
                meal_session_id=sid,
                amount=Decimal("60.00"),
                status=PaymentStatus.PAID,
                provider_reference=f"PAY_{ctx['suffix']}",
            )
        )
        db.commit()

    paid_entry = _scan(ctx["staff_headers"], sid, ctx["bc_day_scholar"], "ENTRY")
    assert paid_entry.status_code == 200
    assert paid_entry.json()["result"] == "APPROVED"
    assert paid_entry.json()["occupancy"] == 1

    # Add second valid student to fill capacity (capacity=2).
    hostel_entry = _scan(ctx["staff_headers"], sid, ctx["bc_hostel_ok"], "ENTRY")
    assert hostel_entry.status_code == 200
    assert hostel_entry.json()["result"] == "APPROVED"
    assert hostel_entry.json()["occupancy"] == 2

    # Create a third valid student and verify CAPACITY_FULL rejection.
    bc_third = f"003333{ctx['suffix']}"
    with SessionLocal() as db:
        s3 = Student(
            roll_number=f"PSH3_{ctx['suffix'].upper()}",
            name="Third Valid",
            department="IT",
            year=1,
            category=StudentCategory.HOSTEL,
            barcode_hash=hash_barcode(bc_third),
            is_active=True,
        )
        db.add(s3)
        db.flush()
        db.add(
            MealPlan(
                student_id=s3.id,
                valid_from=date(2090, 1, 1),
                valid_to=date(2099, 12, 31),
                breakfast=True,
                lunch=True,
                dinner=True,
                is_active=True,
            )
        )
        db.commit()
        s3_id = s3.id

    try:
        full_resp = _scan(ctx["staff_headers"], sid, bc_third, "ENTRY")
        assert full_resp.status_code == 200
        assert full_resp.json()["result"] == "REJECTED"
        assert full_resp.json()["reason_code"] == "CAPACITY_FULL"
        assert full_resp.json()["occupancy"] == 2

        occ_resp = client.get(
            f"/api/v1/occupancy?meal_session_id={sid}",
            headers=ctx["staff_headers"],
        )
        assert occ_resp.status_code == 200
        occ = occ_resp.json()
        assert occ["occupancy"] == 2
        assert occ["capacity"] == 2
        assert occ["available"] == 0
        assert len(occ["recent_events"]) >= 4
    finally:
        with SessionLocal() as db:
            db.execute(
                delete(AttendanceEvent).where(AttendanceEvent.student_id == s3_id)
            )
            db.execute(delete(MealPlan).where(MealPlan.student_id == s3_id))
            db.execute(delete(Student).where(Student.id == s3_id))
            db.commit()


def test_unknown_inactive_closed_and_rbac_checks(scan_ctx) -> None:
    """Verify STUDENT_NOT_FOUND, STUDENT_INACTIVE, SESSION_CLOSED, and 403 for STUDENT."""
    ctx = scan_ctx

    unknown = _scan(
        ctx["staff_headers"], ctx["open_session_id"], "UNKNOWN_BARCODE", "ENTRY"
    )
    assert unknown.status_code == 200
    assert unknown.json()["result"] == "REJECTED"
    assert unknown.json()["reason_code"] == "STUDENT_NOT_FOUND"

    inactive = _scan(
        ctx["staff_headers"], ctx["open_session_id"], ctx["bc_inactive"], "ENTRY"
    )
    assert inactive.status_code == 200
    assert inactive.json()["result"] == "REJECTED"
    assert inactive.json()["reason_code"] == "STUDENT_INACTIVE"

    closed = _scan(
        ctx["staff_headers"], ctx["closed_session_id"], ctx["bc_hostel_ok"], "ENTRY"
    )
    assert closed.status_code == 200
    assert closed.json()["result"] == "REJECTED"
    assert closed.json()["reason_code"] == "SESSION_CLOSED"

    forbidden_scan = _scan(
        ctx["student_headers"], ctx["open_session_id"], ctx["bc_hostel_ok"], "ENTRY"
    )
    assert forbidden_scan.status_code == 403

    forbidden_occ = client.get(
        f"/api/v1/occupancy?meal_session_id={ctx['open_session_id']}",
        headers=ctx["student_headers"],
    )
    assert forbidden_occ.status_code == 403
