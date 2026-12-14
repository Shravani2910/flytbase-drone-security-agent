"""Deterministic, persisted-record analyst queries."""

from fastapi import APIRouter, Depends

from api.dependencies import (
    get_insight_service,
    get_monitoring_service,
    require_session,
)
from api.schemas.requests import AnalystQueryRequest
from api.schemas.responses import AnalystQueryResponse
from services.insight_service import InsightService
from services.monitoring_service import MonitoringService


router = APIRouter(tags=["analyst"])


@router.post(
    "/sessions/{session_id}/analyst/query",
    response_model=AnalystQueryResponse,
)
def query_analyst(
    session_id: str,
    request: AnalystQueryRequest,
    monitoring: MonitoringService = Depends(get_monitoring_service),
    insights: InsightService = Depends(get_insight_service),
) -> dict:
    session = require_session(monitoring, session_id)["session"]
    return {
        "session_id": session_id,
        "source_type": session["source_type"],
        **insights.answer(session_id, request.question),
    }
