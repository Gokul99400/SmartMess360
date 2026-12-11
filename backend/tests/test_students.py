"""Tests for Admin Student Management, HMAC-SHA256 barcodes, CSV import, and RBAC."""

import hashlib
import hmac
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

from app.config import settings  # noqa: E402
from app.core.security import hash_barcode, hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import AuditLog, User  # noqa: E402

client = TestClient(app)


@pytest.fixture()
def student_test_context():
    """Create isolated ADMIN and STAFF users and clean up all test students/users."""
    suffix = uuid.uuid4().hex[:8].upper()
    admin_username = f"pytest_stu_admin_{suffix.lower()}"
    staff_username = f"pytest_stu_staff_{suffix.lower()}"
    password = "TestPass@123"
    tracked_roll_prefixes = [f"PT{suffix}"]
    extra_rolls: list[str] = []

    with SessionLocal() as db:
        admin = User(
            username=admin_username,
            full_name="Pytest Student Admin",
            password_hash=hash_password(password),
            role=UserRole.ADMIN,
            is_active=True,
        )
        staff = User(
            username=staff_username,
            full_name="Pytest Student Staff",
            password_hash=hash_password(password),
            role=UserRole.STAFF,
            is_active=True,
        )
        db.add_all([admin, staff])
        db.commit()
        db.refresh(admin)
        db.refresh(staff)

    admin_token = client.post(
        "/api/v1/auth/login",
        json={"username": admin_username, "password": password},
    ).json()["access_token"]
    staff_token = client.post(
        "/api/v1/auth/login",
        json={"username": staff_username, "password": password},
    ).json()["access_token"]

    yield {
        "suffix": suffix,
        "admin": admin,
        "admin_headers": {"Authorization": f"Bearer {admin_token}"},
        "staff_headers": {"Authorization": f"Bearer {staff_token}"},
        "track_roll": extra_rolls.append,
    }

    with SessionLocal() as db:
        for prefix in tracked_roll_prefixes:
            db.execute(delete(Student).where(Student.roll_number.like(f"{prefix}%")))
        if extra_rolls:
            db.execute(delete(Student).where(Student.roll_number.in_(extra_rolls)))

        user_ids = list(
            db.scalars(
                select(User.id).where(User.username.in_([admin_username, staff_username]))
            ).all()
        )
        if user_ids:
            db.execute(delete(AuditLog).where(AuditLog.user_id.in_(user_ids)))
            db.execute(delete(User).where(User.id.in_(user_ids)))
        db.commit()


def test_hmac_barcode_preserves_leading_zeros_and_hides_raw_value(
    student_test_context,
) -> None:
    """Leading-zero barcode is hashed with HMAC-SHA256 + pepper and never returned."""
    ctx = student_test_context
    roll = f"PT{ctx['suffix']}01"
    raw_barcode = f"001245{ctx['suffix']}"

    with pytest.raises(ValueError):
        hash_barcode("   ")

    resp = client.post(
        "/api/v1/students",
        headers=ctx["admin_headers"],
        json={
            "roll_number": roll.lower(),
            "name": "Ananya Rao",
            "department": "Computer Science",
            "year": 2,
            "category": "HOSTEL",
            "barcode": f"  {raw_barcode}  ",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["roll_number"] == roll
    assert data["has_barcode"] is True
    assert "barcode" not in data
    assert "barcode_hash" not in data
    assert raw_barcode not in resp.text

    expected_hmac = hmac.new(
        settings.barcode_pepper.encode("utf-8"),
        raw_barcode.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    unpadded_hmac = hmac.new(
        settings.barcode_pepper.encode("utf-8"),
        raw_barcode.lstrip("0").encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    with SessionLocal() as db:
        student = db.scalar(select(Student).where(Student.roll_number == roll))
        assert student is not None
        assert student.barcode_hash == expected_hmac
        assert student.barcode_hash != unpadded_hmac


def test_duplicate_roll_number_and_barcode_rejected_409(
    student_test_context,
) -> None:
    """Duplicate roll_number or barcode returns HTTP 409 Conflict."""
    ctx = student_test_context
    roll_a = f"PT{ctx['suffix']}10"
    roll_b = f"PT{ctx['suffix']}11"
    barcode_a = f"0099{ctx['suffix']}A"

    first = client.post(
        "/api/v1/students",
        headers=ctx["admin_headers"],
        json={
            "roll_number": roll_a,
            "name": "First Student",
            "department": "ECE",
            "year": 1,
            "category": "HOSTEL",
            "barcode": barcode_a,
        },
    )
    assert first.status_code == 201

    dup_roll = client.post(
        "/api/v1/students",
        headers=ctx["admin_headers"],
        json={
            "roll_number": roll_a.lower(),
            "name": "Duplicate Roll",
            "department": "ECE",
            "year": 1,
            "category": "HOSTEL",
        },
    )
    assert dup_roll.status_code == 409

    dup_barcode = client.post(
        "/api/v1/students",
        headers=ctx["admin_headers"],
        json={
            "roll_number": roll_b,
            "name": "Duplicate Barcode",
            "department": "ECE",
            "year": 2,
            "category": "DAY_SCHOLAR",
            "barcode": barcode_a,
        },
    )
    assert dup_barcode.status_code == 409


def test_search_filter_update_and_deactivate_student(
    student_test_context,
) -> None:
    """Search by roll/name, filter by category/active, update category & deactivate."""
    ctx = student_test_context
    roll_h = f"PT{ctx['suffix']}20"
    roll_d = f"PT{ctx['suffix']}21"

    r1 = client.post(
        "/api/v1/students",
        headers=ctx["admin_headers"],
        json={
            "roll_number": roll_h,
            "name": f"Meera Hostel {ctx['suffix']}",
            "department": "CSE",
            "year": 3,
            "category": "HOSTEL",
        },
    )
    assert r1.status_code == 201

    r2 = client.post(
        "/api/v1/students",
        headers=ctx["admin_headers"],
        json={
            "roll_number": roll_d,
            "name": f"Karthik Day {ctx['suffix']}",
            "department": "MECH",
            "year": 2,
            "category": "DAY_SCHOLAR",
        },
    )
    assert r2.status_code == 201
    day_student_id = r2.json()["id"]

    by_name = client.get(
        f"/api/v1/students?search=meera%20hostel%20{ctx['suffix'].lower()}",
        headers=ctx["admin_headers"],
    )
    assert by_name.status_code == 200
    assert by_name.json()["total"] == 1
    assert by_name.json()["items"][0]["roll_number"] == roll_h

    by_roll_and_cat = client.get(
        f"/api/v1/students?search={roll_d}&category=DAY_SCHOLAR",
        headers=ctx["admin_headers"],
    )
    assert by_roll_and_cat.status_code == 200
    assert by_roll_and_cat.json()["total"] == 1
    assert by_roll_and_cat.json()["items"][0]["roll_number"] == roll_d

    updated = client.patch(
        f"/api/v1/students/{day_student_id}",
        headers=ctx["admin_headers"],
        json={"category": "HOSTEL", "is_active": False},
    )
    assert updated.status_code == 200
    assert updated.json()["category"] == "HOSTEL"
    assert updated.json()["is_active"] is False

    active_only = client.get(
        f"/api/v1/students?search=PT{ctx['suffix']}&is_active=true",
        headers=ctx["admin_headers"],
    )
    assert active_only.status_code == 200
    rolls = [item["roll_number"] for item in active_only.json()["items"]]
    assert roll_h in rolls
    assert roll_d not in rolls


def test_csv_bulk_import_mixed_valid_and_invalid_rows(
    student_test_context,
) -> None:
    """CSV import persists valid rows and reports exact row-level errors for bad ones."""
    ctx = student_test_context
    s = ctx["suffix"]
    roll_ok_1 = f"PT{s}31"
    roll_ok_2 = f"PT{s}32"
    roll_bad_year = f"PT{s}33"
    roll_bad_cat = f"PT{s}34"
    roll_dup_barcode = f"PT{s}35"
    bc_1 = f"0077{s}1"

    csv_content = (
        "roll_number,name,department,year,category,barcode\n"
        f"{roll_ok_1},Valid One,CSE,1,HOSTEL,{bc_1}\n"
        f"{roll_bad_year},Bad Year,CSE,9,HOSTEL,0077{s}2\n"
        f"{roll_bad_cat},Bad Category,ECE,2,VISITOR,0077{s}3\n"
        f"{roll_ok_1},Dup Roll,CSE,2,HOSTEL,0077{s}4\n"
        f"{roll_dup_barcode},Dup Barcode,IT,3,DAY_SCHOLAR,{bc_1}\n"
        f",Missing Roll,MECH,2,HOSTEL,0077{s}5\n"
        f"{roll_ok_2},Valid Two,EEE,4,DAY_SCHOLAR,\n"
    )

    resp = client.post(
        "/api/v1/students/import",
        headers=ctx["admin_headers"],
        files={"file": ("roster.csv", csv_content.encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 200
    report = resp.json()
    assert report["imported_count"] == 2
    assert report["failed_count"] == 5
    assert [err["row"] for err in report["errors"]] == [3, 4, 5, 6, 7]
    assert report["errors"][0]["roll_number"] == roll_bad_year
    assert "range" in report["errors"][0]["reason"].lower()
    assert report["errors"][1]["roll_number"] == roll_bad_cat
    assert "category" in report["errors"][1]["reason"].lower()
    assert report["errors"][2]["roll_number"] == roll_ok_1
    assert "duplicate roll_number" in report["errors"][2]["reason"].lower()
    assert report["errors"][3]["roll_number"] == roll_dup_barcode
    assert "duplicate barcode" in report["errors"][3]["reason"].lower()
    assert report["errors"][4]["roll_number"] == "-"
    assert "roll_number" in report["errors"][4]["reason"].lower()

    sample_resp = client.get(
        "/api/v1/students/sample-csv",
        headers=ctx["admin_headers"],
    )
    assert sample_resp.status_code == 200
    assert "SAMPLE001" in sample_resp.text
    assert "ST001" in sample_resp.text


def test_staff_forbidden_from_student_endpoints(
    student_test_context,
) -> None:
    """STAFF users receive HTTP 403 on all Admin Student Management endpoints."""
    ctx = student_test_context

    assert (
        client.get("/api/v1/students", headers=ctx["staff_headers"]).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/students",
            headers=ctx["staff_headers"],
            json={
                "roll_number": f"PT{ctx['suffix']}99",
                "name": "Blocked",
                "department": "CSE",
                "year": 1,
                "category": "HOSTEL",
            },
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/students/{uuid.uuid4()}",
            headers=ctx["staff_headers"],
            json={"name": "Blocked"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/students/import",
            headers=ctx["staff_headers"],
            files={"file": ("test.csv", b"roll_number,name\n", "text/csv")},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/students/sample-csv",
            headers=ctx["staff_headers"],
        ).status_code
        == 403
    )
