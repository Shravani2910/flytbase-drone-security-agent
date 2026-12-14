"""Alert filtering and acknowledgement endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query

from api.dependencies import get_database, get_monitoring_service, require_session
from api.schemas.responses import AlertAcknowledgeResponse, AlertListResponse
from database.db import Database
from services.monitoring_service import MonitoringService


router = APIRouter(tags=["alerts"])


@router.get("/sessions/{session_id}/alerts", response_model=AlertListResponse)
def list_alerts(
    session_id: str,
    severity: str | None = Query(
        default=None,
        pattern="^(CRITICAL|HIGH|MEDIUM|LOW|INFO)$",
    ),
    acknowledged: bool | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    database: Database = Depends(get_database),
    monitoring: MonitoringService = Depends(get_monitoring_service),
) -> dict:
    session = require_session(monitoring, session_id)
    alerts = database.list_alerts(session_id)
    if severity is not None:
        alerts = [item for item in alerts if item["severity"] == severity]
    if acknowledged is not None:
        alerts = [
            item for item in alerts
            if bool(item["acknowledged"]) is acknowledged
        ]
    total = len(alerts)
    return {
        "session_id": session_id,
        "source_type": session["session"]["source_type"],
        "items": alerts[offset:offset + limit],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post(
    "/sessions/{session_id}/alerts/{alert_id}/acknowledge",
    response_model=AlertAcknowledgeResponse,
)
def acknowledge_alert(
    session_id: str,
    alert_id: str,
    database: Database = Depends(get_database),
    monitoring: MonitoringService = Depends(get_monitoring_service),
) -> dict:
    session = require_session(monitoring, session_id)
    existing = next(
        (item for item in database.list_alerts(session_id) if item["id"] == alert_id),
        None,
    )
    if existing is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    database.acknowledge_alert(alert_id)
    updated = next(
        item for item in database.list_alerts(session_id) if item["id"] == alert_id
    )
    return {
        "session_id": session_id,
        "source_type": session["session"]["source_type"],
        "alert": updated,
    }
