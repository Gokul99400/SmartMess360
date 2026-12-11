"""Tests for Day-Scholar Billing, Payment Orders, Webhook Verification, and Receipts."""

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
from app.models.student import Student  # noqa: E402
from app.models.user import AuditLog, User  # noqa: E402
from app.services.payment_service import compute_webhook_signature  # noqa: E402

client = TestClient(app)


@pytest.fixture()
def payment_ctx():
    """Create isolated staff, student users, students, and sessions with cleanup."""
    suffix = uuid.uuid4().hex[:8]
    staff_username = f"pytest_pay_staff_{suffix}"
    student_username = f"pytest_pay_stu_{suffix}"
    password = "TestPass@123"
    session_date = date(2092, 1, 1) + timedelta(days=random.randint(0, 3000))

    bc_day_paid = f"006101{suffix}"
    bc_day_failed = f"006201{suffix}"

    with SessionLocal() as db:
        staff = User(
            username=staff_username,
            full_name="Pytest Billing Staff",
            password_hash=hash_password(password),
            role=UserRole.STAFF,
            is_active=True,
        )
        stu_user = User(
            username=student_username,
            full_name="Pytest Billing Student",
            password_hash=hash_password(password),
            role=UserRole.STUDENT,
            is_active=True,
        )
        day_paid = Student(
            roll_number=f"PPD1_{suffix.upper()}",
            name="Day Scholar Paid",
            department="CSE",
            year=2,
            category=StudentCategory.DAY_SCHOLAR,
            barcode_hash=hash_barcode(bc_day_paid),
            is_active=True,
        )
        day_failed = Student(
            roll_number=f"PPD2_{suffix.upper()}",
            name="Day Scholar Failed",
            department="ECE",
            year=3,
            category=StudentCategory.DAY_SCHOLAR,
            barcode_hash=hash_barcode(bc_day_failed),
            is_active=True,
        )
        hostel = Student(
            roll_number=f"PPH1_{suffix.upper()}",
            name="Hostel Student",
            department="IT",
            year=1,
            category=StudentCategory.HOSTEL,
            is_active=True,
        )
        open_session = MealSession(
            date=session_date,
            meal_type=MealType.LUNCH,
            start_time=time(12, 0),
            end_time=time(14, 0),
            day_scholar_price=Decimal("75.50"),
            capacity=50,
            is_open=True,
        )
        closed_session = MealSession(
            date=session_date,
            meal_type=MealType.DINNER,
            start_time=time(19, 30),
            end_time=time(21, 30),
            day_scholar_price=Decimal("80.00"),
            capacity=50,
            is_open=False,
        )
        db.add_all(
            [
                staff,
                stu_user,
                day_paid,
                day_failed,
                hostel,
                open_session,
                closed_session,
            ]
        )
        db.commit()

        student_ids = [day_paid.id, day_failed.id, hostel.id]
        session_ids = [open_session.id, closed_session.id]
        day_paid_id = day_paid.id
        day_failed_id = day_failed.id
        hostel_id = hostel.id
        open_session_id = open_session.id
        closed_session_id = closed_session.id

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
        "day_paid_id": day_paid_id,
        "day_failed_id": day_failed_id,
        "hostel_id": hostel_id,
        "open_session_id": open_session_id,
        "closed_session_id": closed_session_id,
        "bc_day_paid": bc_day_paid,
        "bc_day_failed": bc_day_failed,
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
        db.execute(
            delete(AuditLog).where(
                AuditLog.action.in_(
                    [
                        "PAYMENT_WEBHOOK_INVALID_SIGNATURE",
                        "PAYMENT_WEBHOOK_PAID",
                        "PAYMENT_WEBHOOK_FAILED",
                    ]
                )
                & AuditLog.details.contains("order_")
            )
        )
        if user_ids:
            db.execute(delete(User).where(User.id.in_(user_ids)))
        db.commit()


def test_create_order_rejects_hostel_and_closed_session(payment_ctx) -> None:
    """HOSTEL students and closed sessions are rejected with HTTP 400."""
    ctx = payment_ctx

    hostel_resp = client.post(
        "/api/v1/payments/orders",
        headers=ctx["staff_headers"],
        json={
            "student_id": str(ctx["hostel_id"]),
            "meal_session_id": str(ctx["open_session_id"]),
        },
    )
    assert hostel_resp.status_code == 400
    assert "hostel" in hostel_resp.json()["detail"].lower()

    closed_resp = client.post(
        "/api/v1/payments/orders",
        headers=ctx["staff_headers"],
        json={
            "student_id": str(ctx["day_paid_id"]),
            "meal_session_id": str(ctx["closed_session_id"]),
        },
    )
    assert closed_resp.status_code == 400


def test_order_webhook_verification_replay_duplicate_and_gate_entry(
    payment_ctx,
) -> None:
    """Order PENDING -> invalid sig 401 -> valid webhook PAID -> replay idempotent -> gate ENTRY APPROVED."""
    ctx = payment_ctx

    order_resp = client.post(
        "/api/v1/payments/orders",
        headers=ctx["staff_headers"],
        json={
            "student_id": str(ctx["day_paid_id"]),
            "meal_session_id": str(ctx["open_session_id"]),
        },
    )
    assert order_resp.status_code == 201
    order = order_resp.json()
    assert order["status"] == "PENDING"
    assert Decimal(str(order["amount"])) == Decimal("75.50")
    assert order["currency"] == "INR"
    order_id = order["order_id"]
    payment_uuid = order["payment_id"]

    # Tampered / missing webhook signature must return HTTP 401 and leave payment PENDING.
    bad_sig_resp = client.post(
        "/api/v1/payments/webhook",
        headers={"X-Webhook-Signature": "deadbeef_tampered"},
        json={
            "order_id": order_id,
            "payment_id": f"pay_test_{ctx['suffix']}",
            "event_status": "PAID",
        },
    )
    assert bad_sig_resp.status_code == 401

    missing_sig_resp = client.post(
        "/api/v1/payments/webhook",
        json={
            "order_id": order_id,
            "payment_id": f"pay_test_{ctx['suffix']}",
            "event_status": "PAID",
        },
    )
    assert missing_sig_resp.status_code == 401

    with SessionLocal() as db:
        p = db.scalar(select(Payment).where(Payment.id == uuid.UUID(payment_uuid)))
        assert p is not None
        assert p.status == PaymentStatus.PENDING
        original_created_at = p.created_at

    # Valid signed webhook transitions PENDING -> PAID.
    provider_pay_id = f"pay_valid_{ctx['suffix']}"
    valid_sig = compute_webhook_signature(order_id, provider_pay_id, "PAID")
    paid_resp = client.post(
        "/api/v1/payments/webhook",
        headers={"X-Webhook-Signature": valid_sig},
        json={
            "order_id": order_id,
            "payment_id": provider_pay_id,
            "event_status": "PAID",
        },
    )
    assert paid_resp.status_code == 200
    assert paid_resp.json()["status"] == "PAID"

    # Replayed duplicate webhook is idempotent and returns ALREADY_PAID.
    replay_resp = client.post(
        "/api/v1/payments/webhook",
        headers={"X-Webhook-Signature": valid_sig},
        json={
            "order_id": order_id,
            "payment_id": provider_pay_id,
            "event_status": "PAID",
        },
    )
    assert replay_resp.status_code == 200
    assert replay_resp.json()["status"] == "ALREADY_PAID"
    assert replay_resp.json()["message"] == "Webhook already processed"

    with SessionLocal() as db:
        p = db.scalar(select(Payment).where(Payment.id == uuid.UUID(payment_uuid)))
        assert p is not None
        assert p.status == PaymentStatus.PAID
        assert p.created_at == original_created_at

    # Duplicate paid order for same student + meal_session must be rejected with HTTP 409.
    dup_order = client.post(
        "/api/v1/payments/orders",
        headers=ctx["staff_headers"],
        json={
            "student_id": str(ctx["day_paid_id"]),
            "meal_session_id": str(ctx["open_session_id"]),
        },
    )
    assert dup_order.status_code == 409

    # Receipt and listing endpoints work properly.
    receipt_resp = client.get(
        f"/api/v1/payments/{payment_uuid}/receipt",
        headers=ctx["staff_headers"],
    )
    assert receipt_resp.status_code == 200
    assert receipt_resp.json()["status"] == "PAID"
    assert receipt_resp.json()["receipt_number"].startswith("RCPT-")

    list_resp = client.get(
        f"/api/v1/payments?meal_session_id={ctx['open_session_id']}&status=PAID",
        headers=ctx["staff_headers"],
    )
    assert list_resp.status_code == 200
    assert any(item["id"] == payment_uuid for item in list_resp.json())

    # Verified PAID day scholar can now scan ENTRY at Stage 5 gate scanner!
    scan_resp = client.post(
        "/api/v1/scans/process",
        headers=ctx["staff_headers"],
        json={
            "barcode_value": ctx["bc_day_paid"],
            "meal_session_id": str(ctx["open_session_id"]),
            "direction": "ENTRY",
        },
    )
    assert scan_resp.status_code == 200
    assert scan_resp.json()["result"] == "APPROVED"
    assert scan_resp.json()["category"] == "DAY_SCHOLAR"
    assert scan_resp.json()["occupancy"] == 1


def test_failed_payment_keeps_gate_entry_blocked_and_rbac(payment_ctx) -> None:
    """FAILED webhook keeps gate ENTRY blocked with PAYMENT_REQUIRED; STUDENT gets 403."""
    ctx = payment_ctx

    order_resp = client.post(
        "/api/v1/payments/orders",
        headers=ctx["staff_headers"],
        json={
            "student_id": str(ctx["day_failed_id"]),
            "meal_session_id": str(ctx["open_session_id"]),
        },
    )
    assert order_resp.status_code == 201
    order_id = order_resp.json()["order_id"]

    sim_fail = client.post(
        "/api/v1/payments/sandbox/simulate",
        headers=ctx["staff_headers"],
        json={"order_id": order_id, "event_status": "FAILED"},
    )
    assert sim_fail.status_code == 200
    assert sim_fail.json()["status"] == "FAILED"

    scan_resp = client.post(
        "/api/v1/scans/process",
        headers=ctx["staff_headers"],
        json={
            "barcode_value": ctx["bc_day_failed"],
            "meal_session_id": str(ctx["open_session_id"]),
            "direction": "ENTRY",
        },
    )
    assert scan_resp.status_code == 200
    assert scan_resp.json()["result"] == "REJECTED"
    assert scan_resp.json()["reason_code"] == "PAYMENT_REQUIRED"

    assert (
        client.post(
            "/api/v1/payments/orders",
            headers=ctx["student_headers"],
            json={
                "student_id": str(ctx["day_failed_id"]),
                "meal_session_id": str(ctx["open_session_id"]),
            },
        ).status_code
        == 403
    )
    assert (
        client.get("/api/v1/payments", headers=ctx["student_headers"]).status_code
        == 403
    )
