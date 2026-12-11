"""Service layer for Admin Student Management, HMAC barcodes, and CSV import."""

import csv
import io
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.security import hash_barcode
from app.models.enums import StudentCategory
from app.models.student import Student
from app.models.user import AuditLog, User
from app.schemas.student import (
    CsvImportErrorItem,
    CsvImportResponse,
    StudentCreate,
    StudentUpdate,
)

REQUIRED_CSV_COLUMNS = (
    "roll_number",
    "name",
    "department",
    "year",
    "category",
    "barcode",
)

SAMPLE_CSV_CONTENT = (
    "roll_number,name,department,year,category,barcode\n"
    "ST001,Aarav Kumar,Computer Science,2,HOSTEL,SAMPLE001\n"
    "ST002,Diya Nair,Electronics,3,DAY_SCHOLAR,SAMPLE002\n"
    "ST003,Rohan Verma,Mechanical,1,HOSTEL,SAMPLE003\n"
)


def _record_audit(
    db: Session,
    actor: User,
    action: str,
    details: str,
) -> None:
    """Attach an audit log entry for an administrative student mutation."""
    db.add(
        AuditLog(
            user_id=actor.id,
            action=action,
            details=details,
        )
    )


def list_students(
    db: Session,
    *,
    search: str | None = None,
    category: StudentCategory | None = None,
    is_active: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Student], int]:
    """Search, filter, and paginate student records."""
    filters = []
    if search:
        term = f"%{search.strip()}%"
        if term != "%%":
            filters.append(
                or_(
                    Student.roll_number.ilike(term),
                    Student.name.ilike(term),
                )
            )
    if category is not None:
        filters.append(Student.category == category)
    if is_active is not None:
        filters.append(Student.is_active == is_active)

    count_stmt = select(func.count(Student.id)).where(*filters)
    total = db.scalar(count_stmt) or 0

    items_stmt = (
        select(Student)
        .where(*filters)
        .order_by(Student.created_at.desc(), Student.roll_number.asc())
        .limit(limit)
        .offset(offset)
    )
    items = list(db.scalars(items_stmt).all())
    return items, total


def create_student(
    db: Session,
    payload: StudentCreate,
    actor: User,
) -> Student:
    """Create a new student, hash optional barcode with HMAC-SHA256, and log audit."""
    roll_number = payload.roll_number.strip().upper()
    existing_roll = db.scalar(
        select(Student).where(func.upper(Student.roll_number) == roll_number)
    )
    if existing_roll is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Student with roll number '{roll_number}' already exists",
        )

    barcode_digest: str | None = None
    if payload.barcode is not None:
        barcode_digest = hash_barcode(payload.barcode)
        existing_barcode = db.scalar(
            select(Student).where(Student.barcode_hash == barcode_digest)
        )
        if existing_barcode is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This barcode is already registered to another student",
            )

    student = Student(
        roll_number=roll_number,
        name=payload.name,
        department=payload.department,
        year=payload.year,
        category=payload.category,
        barcode_hash=barcode_digest,
        is_active=True,
    )
    db.add(student)
    db.flush()

    _record_audit(
        db,
        actor,
        "CREATE_STUDENT",
        (
            f"Admin '{actor.username}' created student '{student.roll_number}' "
            f"(id={student.id}, category={student.category.value}, "
            f"has_barcode={barcode_digest is not None})"
        ),
    )
    db.commit()
    db.refresh(student)
    return student


def update_student(
    db: Session,
    student_id: uuid.UUID,
    payload: StudentUpdate,
    actor: User,
) -> Student:
    """Update student metadata, category, active flag, or re-bind barcode."""
    student = db.scalar(select(Student).where(Student.id == student_id))
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Student not found",
        )

    was_active = student.is_active
    updated_fields: list[str] = []

    if "name" in payload.model_fields_set and payload.name is not None:
        student.name = payload.name
        updated_fields.append("name")
    if "department" in payload.model_fields_set and payload.department is not None:
        student.department = payload.department
        updated_fields.append("department")
    if "year" in payload.model_fields_set and payload.year is not None:
        student.year = payload.year
        updated_fields.append("year")
    if "category" in payload.model_fields_set and payload.category is not None:
        student.category = payload.category
        updated_fields.append(f"category={payload.category.value}")
    if "is_active" in payload.model_fields_set and payload.is_active is not None:
        student.is_active = payload.is_active
        updated_fields.append(f"is_active={payload.is_active}")
    if "barcode" in payload.model_fields_set and payload.barcode is not None:
        new_digest = hash_barcode(payload.barcode)
        conflict = db.scalar(
            select(Student).where(
                Student.barcode_hash == new_digest,
                Student.id != student.id,
            )
        )
        if conflict is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This barcode is already registered to another student",
            )
        student.barcode_hash = new_digest
        updated_fields.append("barcode_rebound")

    action = (
        "DEACTIVATE_STUDENT"
        if was_active and not student.is_active
        else "UPDATE_STUDENT"
    )
    _record_audit(
        db,
        actor,
        action,
        (
            f"Admin '{actor.username}' updated student '{student.roll_number}' "
            f"(id={student.id}, fields={','.join(updated_fields) or 'none'})"
        ),
    )
    db.commit()
    db.refresh(student)
    return student


def _validate_csv_row(
    raw_row: dict[str, str | None],
    seen_rolls: set[str],
    existing_rolls: set[str],
    seen_hashes: set[str],
    existing_hashes: set[str],
) -> tuple[Student | None, str | None, str]:
    """Validate and construct a Student from a single CSV row."""
    roll_number = (raw_row.get("roll_number") or "").strip().upper()
    name = (raw_row.get("name") or "").strip()
    department = (raw_row.get("department") or "").strip()
    year_raw = (raw_row.get("year") or "").strip()
    category_raw = (raw_row.get("category") or "").strip().upper()
    barcode_raw = (raw_row.get("barcode") or "").strip()

    if not roll_number:
        return None, "Missing required field: roll_number", "-"
    if not name:
        return None, "Missing required field: name", roll_number
    if not department:
        return None, "Missing required field: department", roll_number
    if not year_raw:
        return None, "Missing required field: year", roll_number
    if not category_raw:
        return None, "Missing required field: category", roll_number

    try:
        year = int(year_raw)
    except ValueError:
        return None, f"Invalid year '{year_raw}' (must be integer 1-6)", roll_number
    if year < 1 or year > 6:
        return None, f"Year {year} out of allowed range (1-6)", roll_number

    try:
        category = StudentCategory(category_raw)
    except ValueError:
        return (
            None,
            f"Invalid category '{category_raw}' (must be HOSTEL or DAY_SCHOLAR)",
            roll_number,
        )

    if roll_number in seen_rolls:
        return None, f"Duplicate roll_number '{roll_number}' in CSV file", roll_number
    if roll_number in existing_rolls:
        return None, f"Roll number '{roll_number}' already exists in database", roll_number

    barcode_digest: str | None = None
    if barcode_raw:
        barcode_digest = hash_barcode(barcode_raw)
        if barcode_digest in seen_hashes:
            return None, "Duplicate barcode within CSV file", roll_number
        if barcode_digest in existing_hashes:
            return None, "Barcode already registered in database", roll_number

    student = Student(
        roll_number=roll_number,
        name=name,
        department=department,
        year=year,
        category=category,
        barcode_hash=barcode_digest,
        is_active=True,
    )
    return student, None, roll_number


def import_students_csv(
    db: Session,
    file_bytes: bytes,
    actor: User,
) -> CsvImportResponse:
    """Parse and import a CSV file of students row by row with error reporting."""
    try:
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file must be UTF-8 encoded",
        ) from exc

    if not text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded CSV file is empty",
        )

    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file is missing a header row",
        )

    normalized_headers = [
        (col.strip() if col is not None else "") for col in reader.fieldnames
    ]
    reader.fieldnames = normalized_headers
    missing_headers = [
        col for col in REQUIRED_CSV_COLUMNS if col not in normalized_headers
    ]
    if missing_headers:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Missing required CSV columns: {', '.join(missing_headers)}",
        )

    existing_rolls = {
        row.upper()
        for row in db.scalars(select(Student.roll_number)).all()
    }
    existing_hashes = {
        digest
        for digest in db.scalars(
            select(Student.barcode_hash).where(Student.barcode_hash.is_not(None))
        ).all()
        if digest is not None
    }

    seen_rolls: set[str] = set()
    seen_hashes: set[str] = set()
    imported_count = 0
    errors: list[CsvImportErrorItem] = []

    for row_number, raw_row in enumerate(reader, start=2):
        # Skip completely empty trailing lines.
        if all((value or "").strip() == "" for value in raw_row.values()):
            continue

        student, error_reason, roll_label = _validate_csv_row(
            raw_row,
            seen_rolls,
            existing_rolls,
            seen_hashes,
            existing_hashes,
        )
        if error_reason is not None or student is None:
            errors.append(
                CsvImportErrorItem(
                    row=row_number,
                    roll_number=roll_label,
                    reason=error_reason or "Validation failed",
                )
            )
            continue

        seen_rolls.add(student.roll_number)
        if student.barcode_hash is not None:
            seen_hashes.add(student.barcode_hash)

        db.add(student)
        imported_count += 1

    _record_audit(
        db,
        actor,
        "IMPORT_STUDENTS_CSV",
        (
            f"Admin '{actor.username}' ran CSV import: "
            f"imported={imported_count}, failed={len(errors)}"
        ),
    )
    db.commit()

    return CsvImportResponse(
        imported_count=imported_count,
        failed_count=len(errors),
        errors=errors,
    )
