"""Incident timeline and evidence detail endpoints."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from api.dependencies import get_database, get_monitoring_service, require_session
from api.schemas.responses import IncidentDetailResponse, IncidentTimelineResponse
from core.models import parse_timestamp
from database.db import Database
from services.monitoring_service import MonitoringService


router = APIRouter(tags=["incidents"])


@router.get(
    "/sessions/{session_id}/incidents",
    response_model=IncidentTimelineResponse,
)
def list_incidents(
    session_id: str,
    object_type: str | None = Query(default=None, pattern="^(person|vehicle)$"),
    severity: str | None = Query(
        default=None,
        pattern="^(CRITICAL|HIGH|MEDIUM|LOW|INFO)$",
    ),
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    database: Database = Depends(get_database),
    monitoring: MonitoringService = Depends(get_monitoring_service),
) -> dict:
    result = require_session(monitoring, session_id)
    start_utc = parse_timestamp(start) if start is not None else None
    end_utc = parse_timestamp(end) if end is not None else None
    if start_utc is not None and end_utc is not None and start_utc > end_utc:
        raise HTTPException(status_code=422, detail="start must be earlier than or equal to end")

    incidents = database.list_incidents(session_id)
    if object_type is not None:
        incidents = [item for item in incidents if item["object_type"] == object_type]
    if severity is not None:
        incidents = [item for item in incidents if item.get("severity") == severity]
    if start_utc is not None:
        incidents = [
            item for item in incidents
            if parse_timestamp(item["timestamp"]) >= start_utc
        ]
    if end_utc is not None:
        incidents = [
            item for item in incidents
            if parse_timestamp(item["timestamp"]) <= end_utc
        ]
    total = len(incidents)
    return {
        "session_id": session_id,
        "source_type": result["session"]["source_type"],
        "items": incidents[offset:offset + limit],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get(
    "/sessions/{session_id}/incidents/{incident_id}",
    response_model=IncidentDetailResponse,
)
def get_incident_detail(
    session_id: str,
    incident_id: str,
    database: Database = Depends(get_database),
    monitoring: MonitoringService = Depends(get_monitoring_service),
) -> dict:
    result = require_session(monitoring, session_id)
    detail = database.get_incident_details(incident_id)
    if detail is None or detail["incident"]["session_id"] != session_id:
        raise HTTPException(status_code=404, detail="Incident not found")
    return {
        "session_id": session_id,
        "source_type": result["session"]["source_type"],
        "detail": detail,
    }
