"""Liveness and database-readiness endpoints."""

from sqlite3 import Error as SQLiteError

import psycopg
from fastapi import APIRouter, HTTPException, Request

from api.dependencies import get_database
from api.schemas.responses import HealthResponse
from database.db import DatabaseConfigurationError


router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=HealthResponse)
def liveness() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/health/ready", response_model=HealthResponse)
def readiness(request: Request) -> HealthResponse:
    try:
        database = get_database(request)
        database.get_session("__readiness_probe__")
    except (DatabaseConfigurationError, SQLiteError, psycopg.Error, OSError) as exc:
        raise HTTPException(status_code=503, detail="Database is unavailable") from exc
    return HealthResponse(status="ready")
