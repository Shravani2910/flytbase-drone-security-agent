"""Search and filter persisted frame evidence."""

from fastapi import APIRouter, Depends, Query

from api.dependencies import get_database, get_monitoring_service, require_session
from api.schemas.responses import FrameListResponse
from database.db import Database
from services.monitoring_service import MonitoringService


router = APIRouter(tags=["evidence"])


@router.get("/sessions/{session_id}/frames", response_model=FrameListResponse)
def list_frames(
    session_id: str,
    q: str = Query(default="", max_length=200),
    provenance: str | None = Query(
        default=None,
        pattern="^(SIMULATED|REAL_DETECTION)$",
    ),
    object_type: str | None = Query(default=None, pattern="^(person|vehicle)$"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    database: Database = Depends(get_database),
    monitoring: MonitoringService = Depends(get_monitoring_service),
) -> dict:
    session = require_session(monitoring, session_id)
    frames = database.search_frames(session_id, q)
    if provenance is not None:
        frames = [
            frame for frame in frames
            if provenance in (
                frame.get("observation_provenance") or frame.get("provenance") or ""
            )
        ]
    if object_type is not None:
        frames = [
            frame for frame in frames
            if object_type in (frame.get("object_types") or "").split(", ")
        ]
    total = len(frames)
    return {
        "session_id": session_id,
        "source_type": session["session"]["source_type"],
        "items": frames[offset:offset + limit],
        "total": total,
        "limit": limit,
        "offset": offset,
    }
