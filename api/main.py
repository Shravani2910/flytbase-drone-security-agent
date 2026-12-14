"""FastAPI application for the public, simulated security-monitoring demo.

This API has no authentication and must not be used to store real or sensitive
evidence. It does not provide live drone connectivity or real detection.
"""

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routers import alerts, analyst, evidence, health, incidents, sessions
from database.db import Database


API_PREFIX = "/api/v1"
_LOCAL_CORS_ORIGINS = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
)


def configured_cors_origins() -> list[str]:
    """Return explicit browser origins configured for this deployment."""
    configured = os.environ.get("DRONE_SECURITY_CORS_ORIGINS")
    if configured is None:
        return list(_LOCAL_CORS_ORIGINS)
    origins = [origin.strip().rstrip("/") for origin in configured.split(",")]
    if not origins or any(not origin or origin == "*" for origin in origins):
        raise ValueError(
            "DRONE_SECURITY_CORS_ORIGINS must contain explicit, non-wildcard origins"
        )
    return list(dict.fromkeys(origins))


def create_app(database: Database | None = None) -> FastAPI:
    application = FastAPI(
        title="Drone Security Analyst API",
        description=(
            "Public simulated demo API. Do not submit real or sensitive evidence. "
            "No live drone connectivity or real object detection is provided."
        ),
        version="1.0.0",
    )
    application.state.database = database
    application.state.monitoring_service = None
    application.state.insight_service = None
    application.add_middleware(
        CORSMiddleware,
        allow_origins=configured_cors_origins(),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    for route_group in (
        health.router,
        sessions.router,
        incidents.router,
        evidence.router,
        alerts.router,
        analyst.router,
    ):
        application.include_router(route_group, prefix=API_PREFIX)
    return application


app = create_app()
