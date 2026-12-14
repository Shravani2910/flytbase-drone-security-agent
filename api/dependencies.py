"""Application-scoped access to the existing SQLite-backed services."""

from fastapi import Request
from fastapi import HTTPException

from database.db import Database
from services.insight_service import InsightService
from services.monitoring_service import MonitoringService


def require_session(monitoring: MonitoringService, session_id: str) -> dict:
    try:
        return monitoring.get_session(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc


def get_database(request: Request) -> Database:
    database = request.app.state.database
    if database is None:
        database = Database()
        request.app.state.database = database
    return database


def get_monitoring_service(request: Request) -> MonitoringService:
    service = request.app.state.monitoring_service
    if service is None:
        service = MonitoringService(get_database(request))
        request.app.state.monitoring_service = service
    return service


def get_insight_service(request: Request) -> InsightService:
    service = request.app.state.insight_service
    if service is None:
        service = InsightService(get_database(request))
        request.app.state.insight_service = service
    return service
