"""Admin-only Student Management & CSV import endpoints (/api/v1/students)."""

from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.database import get_db
from app.models.enums import StudentCategory, UserRole
from app.models.user import User
from app.schemas.student import (
    CsvImportResponse,
    StudentCreate,
    StudentListResponse,
    StudentResponse,
    StudentUpdate,
)
from app.services import student_service

router = APIRouter(prefix="/students", tags=["Students"])


@router.get("/sample-csv")
def download_sample_csv(
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
) -> Response:
    """Download a sample CSV template for bulk student import (ADMIN-only)."""
    return Response(
        content=student_service.SAMPLE_CSV_CONTENT,
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="students_sample.csv"'
        },
    )


@router.post("/import", response_model=CsvImportResponse)
async def import_students(
    db: Annotated[Session, Depends(get_db)],
    current_admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    file: UploadFile = File(...),
) -> CsvImportResponse:
    """Bulk-import students from CSV with row-level validation (ADMIN-only)."""
    file_bytes = await file.read()
    return student_service.import_students_csv(db, file_bytes, current_admin)


@router.get("", response_model=StudentListResponse)
def list_students(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    search: str | None = Query(default=None, max_length=150),
    category: StudentCategory | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> StudentListResponse:
    """List, search, and filter students (ADMIN-only)."""
    items, total = student_service.list_students(
        db,
        search=search,
        category=category,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )
    return StudentListResponse(
        items=[StudentResponse.from_model(student) for student in items],
        total=total,
    )


@router.post(
    "",
    response_model=StudentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_student(
    payload: StudentCreate,
    db: Annotated[Session, Depends(get_db)],
    current_admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
) -> StudentResponse:
    """Create a student with optional HMAC-SHA256 hashed barcode (ADMIN-only)."""
    student = student_service.create_student(db, payload, current_admin)
    return StudentResponse.from_model(student)


@router.patch("/{student_id}", response_model=StudentResponse)
def update_student(
    student_id: uuid.UUID,
    payload: StudentUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
) -> StudentResponse:
    """Update student details, category, active status, or barcode (ADMIN-only)."""
    student = student_service.update_student(
        db,
        student_id,
        payload,
        current_admin,
    )
    return StudentResponse.from_model(student)
