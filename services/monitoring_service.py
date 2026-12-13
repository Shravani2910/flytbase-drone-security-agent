"""Connect the simulated scenario to existing engines and SQLite evidence."""

from __future__ import annotations

import hashlib

from core.alert_engine import AlertEngine
from core.event_engine import EventEngine
from core.models import Coordinates, Detection, ObjectType
from core.security_engine import SecurityEngine
from core.telemetry import TelemetryProcessor
from core.track_lifecycle import TrackLifecycleCoordinator
from data.demo_scenario import PROVENANCE, build_demo_scenario
from database.db import Database


class MonitoringService:
    """Run and retrieve a deterministic demo without claiming real inference."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def run_demo_session(self) -> dict:
        scenario = build_demo_scenario()
        existing = self.database.get_session(scenario.session_id)
        if existing and existing["status"] == "COMPLETE":
            return self.get_session(scenario.session_id)

        telemetry_by_frame = TelemetryProcessor().associate(
            scenario.telemetry, scenario.frames, max_difference_seconds=2
        )
        detections = []
        for observation in scenario.observations:
            frame = next(frame for frame in scenario.frames if frame.id == observation.frame_id)
            point = telemetry_by_frame.get(frame.id)
            coordinates = (
                Coordinates(point.latitude, point.longitude) if point else None
            )
            detection = Detection(
                id=observation.id,
                object_type=observation.object_type,
                frame_id=frame.id,
                timestamp=frame.timestamp,
                confidence=1.0,
                coordinates=coordinates,
                location=observation.location,
                description=observation.description,
                track_id=observation.track_id,
            )
            detections.append(detection)

        alert_engine = AlertEngine()
        event_engine = EventEngine()
        security_engine = SecurityEngine(
            zones=[scenario.restricted_zone],
            loitering_threshold_seconds=300,
            alert_engine=alert_engine,
        )
        lifecycle = TrackLifecycleCoordinator(event_engine, security_engine)
        active_tracks: set[str] = set()
        for detection in detections:
            event_ids_before = {event.id for event in event_engine.events}
            events = event_engine.process_detections([detection])
            event = next(
                item for item in events if detection.id in item.detection_ids
            )
            if event.id not in event_ids_before:
                event.id = _stable_id(
                    "incident", scenario.session_id, detection.id
                )
            security_engine.evaluate([event])
            if detection.track_id:
                active_tracks.add(detection.track_id)
            if (
                detection.object_type == ObjectType.VEHICLE
                and "outside the monitored property" in detection.description.lower()
            ):
                lifecycle.end_track(detection.track_id or "")
                active_tracks.discard(detection.track_id or "")

        for track_id in sorted(active_tracks):
            lifecycle.end_track(track_id)

        missing_telemetry = len(scenario.frames) - len(telemetry_by_frame)
        notes = (
            f"{missing_telemetry} frame(s) have no associated telemetry."
            if missing_telemetry
            else ""
        )
        self.database.ingest(
            session={
                "id": scenario.session_id,
                "name": scenario.name,
                "source_type": PROVENANCE,
                "status": "INCOMPLETE" if missing_telemetry else "COMPLETE",
                "started_at": scenario.started_at.isoformat(),
                "ended_at": scenario.ended_at.isoformat(),
                "incomplete_notes": notes,
            },
            frames=scenario.frames,
            telemetry=scenario.telemetry,
            detections=detections,
            events=event_engine.events,
            alerts=alert_engine.history,
            frame_telemetry=telemetry_by_frame,
            provenance=PROVENANCE,
        )
        return self.get_session(scenario.session_id)

    def get_session(self, session_id: str) -> dict:
        session = self.database.get_session(session_id)
        if session is None:
            raise KeyError(f"Unknown monitoring session: {session_id!r}")
        return {
            "session": session,
            "overview": self.database.get_overview(session_id),
            "incidents": self.database.list_incidents(session_id),
            "alerts": self.database.list_alerts(session_id),
            "frames": self.database.search_frames(session_id),
        }


def _stable_id(prefix: str, *parts: str) -> str:
    identity = "\x1f".join(parts).encode("utf-8")
    return f"{prefix}-{hashlib.sha256(identity).hexdigest()[:24]}"
