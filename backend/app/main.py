"""FastAPI application entrypoint, CORS setup, lifespan, and health endpoint."""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import auth, entitlements, meals, payments, scans, students, users
from app.config import settings
from app.database import engine, ping_database

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Manage startup connectivity check and clean engine disposal on shutdown."""
    if ping_database():
        logger.info("PostgreSQL connection verified on startup.")
    else:
        logger.warning("PostgreSQL unreachable during startup.")
    try:
        yield
    finally:
        engine.dispose()
        logger.info("Database engine disposed.")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/v1")
app.include_router(users.router, prefix="/api/v1")
app.include_router(students.router, prefix="/api/v1")
app.include_router(meals.router, prefix="/api/v1")
app.include_router(entitlements.router, prefix="/api/v1")
app.include_router(scans.router, prefix="/api/v1")
app.include_router(payments.router, prefix="/api/v1")


@app.get("/api/v1/health", tags=["Health"])
def health_check() -> JSONResponse:
    """Execute SELECT 1 against PostgreSQL and report API & DB health."""
    if ping_database():
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": "ok",
                "database": "connected",
                "version": settings.app_version,
            },
        )

    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "status": "error",
            "database": "disconnected",
            "version": settings.app_version,
        },
    )
