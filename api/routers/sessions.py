"""Demo and session overview/report endpoints."""

from fastapi import APIRouter, Depends

from api.dependencies import (
    get_insight_service,
    get_monitoring_service,
    require_session,
)
from api.schemas.responses import (
    DemoSessionResponse,
    SessionOverviewResponse,
    SessionReportResponse,
    SessionResponse,
)
from services.insight_service import InsightService
from services.monitoring_service import MonitoringService


router = APIRouter(tags=["sessions"])


@router.post("/demo/run", response_model=DemoSessionResponse)
def run_demo(
    monitoring: MonitoringService = Depends(get_monitoring_service),
) -> dict:
    result = monitoring.run_demo_session()
    return {**result, "source_type": result["session"]["source_type"]}


@router.get("/sessions/{session_id}", response_model=SessionResponse)
def get_session(
    session_id: str,
    monitoring: MonitoringService = Depends(get_monitoring_service),
) -> dict:
    result = require_session(monitoring, session_id)
    return {
        "session": result["session"],
        "source_type": result["session"]["source_type"],
    }


@router.get(
    "/sessions/{session_id}/overview",
    response_model=SessionOverviewResponse,
)
def get_overview(
    session_id: str,
    monitoring: MonitoringService = Depends(get_monitoring_service),
) -> dict:
    result = require_session(monitoring, session_id)
    return {
        "session_id": session_id,
        "source_type": result["session"]["source_type"],
        "overview": result["overview"],
    }


@router.get(
    "/sessions/{session_id}/report",
    response_model=SessionReportResponse,
)
def get_report(
    session_id: str,
    monitoring: MonitoringService = Depends(get_monitoring_service),
    insights: InsightService = Depends(get_insight_service),
) -> dict:
    result = require_session(monitoring, session_id)
    return insights.session_summary(session_id) | {
        "source_type": result["session"]["source_type"],
    }
