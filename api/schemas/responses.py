"""Response contracts for session-scoped monitoring records."""

from typing import Any

from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    status: str


class SessionRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    name: str
    source_type: str
    status: str
    started_at: str
    ended_at: str | None = None
    incomplete_notes: str = ""


class OverviewRecord(BaseModel):
    frames: int
    observations: int
    incidents: int
    active_incidents: int
    alerts: int
    vehicle_entries: int
    frames_without_telemetry: int


class IncidentRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    session_id: str
    object_type: str
    track_id: str | None = None
    timestamp: str
    last_seen_at: str
    description: str
    location: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    detection_count: int
    status: str
    severity: str | None = None
    triggering_location: str | None = None
    rule_ids: str | None = None
    evidence_frame_ids: str | None = None


class AlertRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    session_id: str
    rule_id: str
    severity: str
    timestamp: str
    description: str
    location: str | None = None
    acknowledged: bool
    incident_ids: str | None = None
    evidence_frame_ids: str | None = None


class FrameRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    session_id: str
    frame_index: int
    timestamp: str
    source: str | None = None
    description: str
    provenance: str
    object_types: str | None = None
    observation_provenance: str | None = None
    incident_ids: str | None = None
    telemetry_context: str | None = None


class DemoSessionResponse(BaseModel):
    session: SessionRecord
    source_type: str
    overview: OverviewRecord
    incidents: list[IncidentRecord]
    alerts: list[AlertRecord]
    frames: list[FrameRecord]


class SessionResponse(BaseModel):
    session: SessionRecord
    source_type: str


class SessionOverviewResponse(BaseModel):
    session_id: str
    source_type: str
    overview: OverviewRecord


class IncidentTimelineResponse(BaseModel):
    session_id: str
    source_type: str
    items: list[IncidentRecord]
    total: int
    limit: int
    offset: int


class IncidentDetailRecord(BaseModel):
    incident: dict[str, Any]
    frames: list[dict[str, Any]]
    telemetry: list[dict[str, Any]]
    alerts: list[dict[str, Any]]


class IncidentDetailResponse(BaseModel):
    session_id: str
    source_type: str
    detail: IncidentDetailRecord


class FrameListResponse(BaseModel):
    session_id: str
    source_type: str
    items: list[FrameRecord]
    total: int
    limit: int
    offset: int


class AlertListResponse(BaseModel):
    session_id: str
    source_type: str
    items: list[AlertRecord]
    total: int
    limit: int
    offset: int


class AlertAcknowledgeResponse(BaseModel):
    session_id: str
    source_type: str
    alert: AlertRecord


class AnalystQueryResponse(BaseModel):
    session_id: str
    source_type: str
    supported: bool
    intent: str | None
    answer: str
    records: list[dict[str, Any]]


class SessionReportResponse(BaseModel):
    session_id: str
    source_type: str
    frames_processed: int
    object_observations: int
    distinct_incidents: int
    vehicle_intrusions: int
    alerts_by_severity: dict[str, int]
    important_events: list[dict[str, Any]]
    missing_data: list[str]
    alerts: list[dict[str, Any]]
