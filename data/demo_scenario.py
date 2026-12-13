"""Deterministic, explicitly simulated evidence for the dashboard demo."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from core.models import Coordinates, ObjectType, TelemetryPoint, VideoFrame
from core.security_engine import RestrictedZone


SESSION_ID = "demo-session-main-gate-v1"
SESSION_NAME = "Main Gate — Vehicle Re-entry & Loitering"
BASE_TIME = datetime(2026, 12, 13, 10, 0, 0, tzinfo=timezone.utc)
PROVENANCE = "SIMULATED"


@dataclass(frozen=True)
class ScenarioObservation:
    id: str
    frame_id: str
    object_type: ObjectType
    track_id: str
    description: str
    location: str


@dataclass(frozen=True)
class DemoScenario:
    session_id: str
    name: str
    frames: tuple[VideoFrame, ...]
    telemetry: tuple[TelemetryPoint, ...]
    observations: tuple[ScenarioObservation, ...]
    restricted_zone: RestrictedZone
    started_at: datetime
    ended_at: datetime


def build_demo_scenario() -> DemoScenario:
    """Build the same simulated monitoring session on every invocation."""
    frame_specs = (
        (0, "Vehicle crosses into the monitored property at the main gate."),
        (20, "Person observed near the restricted main gate."),
        (30, "Vehicle remains inside the property near the main gate."),
        (60, "Vehicle exits the monitored property."),
        (180, "Person remains near the restricted main gate."),
        (210, "Vehicle crosses into the monitored property for a second visit."),
        (240, "Vehicle remains inside the property near the main gate."),
        (270, "Vehicle exits the monitored property."),
        (380, "Person remains near the restricted main gate."),
    )
    frames = tuple(
        VideoFrame(
            id=f"demo-frame-{index:03d}",
            timestamp=BASE_TIME + timedelta(seconds=offset),
            source="simulated://drone-demo",
            description=description,
        )
        for index, (offset, description) in enumerate(frame_specs, start=1)
    )

    gate = Coordinates(0.005, 0.005)
    outside = Coordinates(0.02, 0.02)
    observations_by_frame = (
        (1, ObjectType.VEHICLE, "vehicle-demo-01", gate, "Vehicle entering at main gate.", "Main Gate"),
        (2, ObjectType.PERSON, "person-demo-01", gate, "Person observed near the main gate.", "Main Gate"),
        (3, ObjectType.VEHICLE, "vehicle-demo-01", gate, "Vehicle inside the monitored property.", "Main Gate"),
        (4, ObjectType.VEHICLE, "vehicle-demo-01", outside, "Vehicle outside the monitored property.", "Perimeter Road"),
        (5, ObjectType.PERSON, "person-demo-01", gate, "Person remains near the main gate.", "Main Gate"),
        (6, ObjectType.VEHICLE, "vehicle-demo-01", gate, "Vehicle entering at main gate for a second visit.", "Main Gate"),
        (7, ObjectType.VEHICLE, "vehicle-demo-01", gate, "Vehicle inside the monitored property.", "Main Gate"),
        (8, ObjectType.VEHICLE, "vehicle-demo-01", outside, "Vehicle outside the monitored property.", "Perimeter Road"),
        (9, ObjectType.PERSON, "person-demo-01", gate, "Person remains near the main gate.", "Main Gate"),
    )

    telemetry = tuple(
        TelemetryPoint(
            id=f"demo-telemetry-{index:03d}",
            timestamp=frame.timestamp,
            latitude=coordinates.latitude,
            longitude=coordinates.longitude,
            altitude=24.0 + (index % 3),
            location=location,
        )
        for index, (frame, (_, _, _, coordinates, _, location)) in enumerate(
            zip(frames, observations_by_frame),
            start=1,
        )
    )
    observations = tuple(
        ScenarioObservation(
            id=f"demo-observation-{frame_index:03d}",
            frame_id=frames[frame_index - 1].id,
            object_type=object_type,
            track_id=track_id,
            description=description,
            location=location,
        )
        for frame_index, object_type, track_id, _, description, location
        in observations_by_frame
    )
    zone = RestrictedZone(
        id="demo-main-gate-zone",
        name="Restricted Main Gate",
        boundary=(
            Coordinates(0.0, 0.0),
            Coordinates(0.0, 0.01),
            Coordinates(0.01, 0.01),
            Coordinates(0.01, 0.0),
        ),
        object_types=(ObjectType.VEHICLE,),
    )
    return DemoScenario(
        session_id=SESSION_ID,
        name=SESSION_NAME,
        frames=frames,
        telemetry=telemetry,
        observations=observations,
        restricted_zone=zone,
        started_at=frames[0].timestamp,
        ended_at=frames[-1].timestamp,
    )
