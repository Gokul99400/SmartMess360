"""Scanner processing and live occupancy endpoints (/api/v1/scans, /api/v1/occupancy)."""

from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.database import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.scan import (
    OccupancyResponse,
    ScanProcessRequest,
    ScanProcessResponse,
)
from app.services import scan_service

router = APIRouter(tags=["Scanner & Occupancy"])


@router.post("/scans/process", response_model=ScanProcessResponse)
def process_scan(
    payload: ScanProcessRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[
        User, Depends(require_roles(UserRole.STAFF, UserRole.ADMIN))
    ],
) -> ScanProcessResponse:
    """Process a gate barcode ENTRY or EXIT scan atomically (STAFF or ADMIN)."""
    return scan_service.process_scan(db, payload, current_user)


@router.get("/occupancy", response_model=OccupancyResponse)
def read_occupancy(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(UserRole.STAFF, UserRole.ADMIN))],
    meal_session_id: uuid.UUID = Query(...),
) -> OccupancyResponse:
    """Return live occupancy and last 10 scan events for a session (STAFF or ADMIN)."""
    return scan_service.get_occupancy(db, meal_session_id)
