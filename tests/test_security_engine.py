"""Tests for deterministic security rules and alert lifecycle."""

from datetime import datetime, timedelta, timezone

import pytest

from core.alert_engine import AlertEngine
from core.models import Coordinates, ObjectType, SecurityEvent, Severity
from core.security_engine import RestrictedZone, SecurityEngine


BASE_TIME = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


def make_zone(
    zone_id: str = "zone-1",
    name: str = "Configured test zone",
) -> RestrictedZone:
    return RestrictedZone(
        id=zone_id,
        name=name,
        boundary=(
            Coordinates(0, 0),
            Coordinates(0, 10),
            Coordinates(10, 10),
            Coordinates(10, 0),
        ),
    )


def make_event(
    event_id: str,
    object_type: ObjectType | str = ObjectType.PERSON,
    timestamp: datetime = BASE_TIME,
    track_id: str | None = "track-1",
    coordinates: Coordinates | None = None,
    location: str | None = None,
) -> SecurityEvent:
    return SecurityEvent(
        id=event_id,
        object_type=object_type,
        frame_id=f"frame-{event_id}",
        timestamp=timestamp,
        description=f"{str(object_type).capitalize()} detected",
        track_id=track_id,
        coordinates=coordinates,
        location=location,
    )


def test_person_loitering_alerts_at_configured_threshold() -> None:
    engine = SecurityEngine(loitering_threshold_seconds=10)

    engine.evaluate([make_event("event-1")])
    alerts = engine.evaluate([
        make_event("event-2", timestamp=BASE_TIME + timedelta(seconds=10))
    ])

    assert len(alerts) == 1
    assert alerts[0].severity == Severity.MEDIUM
    assert "loitering" in alerts[0].description.lower()
    assert alerts[0].event_ids == ["event-1", "event-2"]


def test_person_leaving_before_threshold_does_not_trigger_loitering() -> None:
    engine = SecurityEngine(loitering_threshold_seconds=10)

    engine.evaluate([make_event("event-1")])
    alerts = engine.evaluate(
        [
            make_event(
                "event-2",
                timestamp=BASE_TIME + timedelta(seconds=5),
            )
        ],
        ended_track_ids=["track-1"],
    )

    assert alerts == []
    assert engine.evaluate(
        [make_event("event-3", timestamp=BASE_TIME + timedelta(seconds=20))]
    ) == []


def test_person_entering_restricted_area_triggers_intrusion_alert() -> None:
    engine = SecurityEngine(zones=[make_zone()])

    alerts = engine.evaluate([
        make_event(
            "event-person",
            coordinates=Coordinates(5, 5),
        )
    ])

    assert len(alerts) == 1
    assert alerts[0].severity == Severity.HIGH
    assert "restricted zone Configured test zone" in alerts[0].description


def test_same_track_in_distinct_zones_creates_distinct_incidents() -> None:
    first_zone = make_zone("zone-A", "Zone A")
    second_zone = RestrictedZone(
        id="zone-B",
        name="Zone B",
        boundary=(
            Coordinates(20, 20),
            Coordinates(20, 30),
            Coordinates(30, 30),
            Coordinates(30, 20),
        ),
    )
    engine = SecurityEngine(zones=[first_zone, second_zone])

    alerts = engine.evaluate([
        make_event("event-A", coordinates=Coordinates(5, 5)),
        make_event(
            "event-B",
            timestamp=BASE_TIME + timedelta(seconds=5),
            coordinates=Coordinates(25, 25),
        ),
    ])

    assert len(alerts) == 2
    assert alerts[0].event_ids == ["event-A"]
    assert alerts[0].location == "Zone A"
    assert alerts[1].event_ids == ["event-B"]
    assert alerts[1].location == "Zone B"


def test_same_track_reentry_creates_a_new_zone_visit_incident() -> None:
    engine = SecurityEngine(zones=[make_zone()])

    alerts = engine.evaluate([
        make_event("entry-1", coordinates=Coordinates(5, 5)),
        make_event(
            "exit",
            timestamp=BASE_TIME + timedelta(seconds=1),
            coordinates=Coordinates(15, 15),
        ),
        make_event(
            "entry-2",
            timestamp=BASE_TIME + timedelta(seconds=2),
            coordinates=Coordinates(5, 5),
        ),
    ])

    assert len(alerts) == 2
    assert alerts[0].event_ids == ["entry-1"]
    assert alerts[1].event_ids == ["entry-2"]


def test_polygon_edge_and_vertex_points_count_as_inside() -> None:
    engine = SecurityEngine(zones=[make_zone()])

    alerts = engine.evaluate([
        make_event("edge-event", coordinates=Coordinates(0, 5)),
        make_event(
            "vertex-event",
            timestamp=BASE_TIME + timedelta(seconds=1),
            track_id="track-2",
            coordinates=Coordinates(0, 0),
        ),
    ])

    assert len(alerts) == 2


def test_vehicle_in_restricted_suspicious_zone_generates_vehicle_alert() -> None:
    zone = make_zone()
    engine = SecurityEngine(
        zones=[zone],
        suspicious_vehicle_zone_ids=[zone.id],
    )

    alerts = engine.evaluate([
        make_event(
            "event-vehicle",
            object_type=ObjectType.VEHICLE,
            track_id=None,
            coordinates=Coordinates(5, 5),
        )
    ])

    assert len(alerts) == 1
    assert alerts[0].severity == Severity.HIGH
    assert "suspicious-vehicle zone" in alerts[0].description


def test_missing_track_id_does_not_create_loitering_alert() -> None:
    engine = SecurityEngine(loitering_threshold_seconds=0)

    alerts = engine.evaluate([
        make_event("event-1", track_id=None),
        make_event(
            "event-2",
            timestamp=BASE_TIME + timedelta(hours=1),
            track_id=None,
        ),
    ])

    assert alerts == []


def test_duplicate_alerts_for_same_incident_are_suppressed() -> None:
    alerts = AlertEngine()

    first = alerts.create_alert(
        ["event-1"],
        BASE_TIME,
        Severity.HIGH,
        "Restricted zone entry",
        incident_key="zone:zone-1:track-1",
    )
    duplicate = alerts.create_alert(
        ["event-1"],
        BASE_TIME + timedelta(seconds=1),
        Severity.HIGH,
        "Restricted zone entry",
        incident_key="zone:zone-1:track-1",
    )

    assert duplicate is first
    assert len(alerts.history) == 1
    assert first.event_ids == ["event-1"]


def test_severity_can_be_configured_and_correlation_keeps_highest() -> None:
    alerts = AlertEngine(correlation_window_seconds=30)
    first = alerts.create_alert(
        ["event-1"],
        BASE_TIME,
        Severity.INFO,
        "Informational observation",
        correlation_key="track:track-1",
    )
    correlated = alerts.create_alert(
        ["event-2"],
        BASE_TIME + timedelta(seconds=5),
        Severity.CRITICAL,
        "Critical rule",
        correlation_key="track:track-1",
    )

    assert correlated is first
    assert first.severity == Severity.CRITICAL
    assert first.event_ids == ["event-1", "event-2"]

    engine = SecurityEngine(
        severity_by_rule={"person_loitering": Severity.INFO},
        loitering_threshold_seconds=0,
    )
    loitering = engine.evaluate([make_event("loiter-event")])
    assert loitering[0].severity == Severity.INFO


def test_related_events_are_correlated_into_one_alert() -> None:
    engine = SecurityEngine(
        zones=[make_zone()],
        loitering_threshold_seconds=10,
        correlation_window_seconds=30,
    )

    engine.evaluate([make_event("event-1")])
    alerts = engine.evaluate([
        make_event(
            "event-2",
            timestamp=BASE_TIME + timedelta(seconds=10),
            coordinates=Coordinates(5, 5),
        )
    ])

    assert len(alerts) == 1
    assert set(alerts[0].event_ids) == {"event-1", "event-2"}
    assert "loitering" in alerts[0].description.lower()
    assert "restricted zone" in alerts[0].description.lower()


def test_empty_inputs_are_safe() -> None:
    engine = SecurityEngine(zones=[make_zone()])

    assert engine.evaluate(None) == []
    assert engine.evaluate([]) == []
    assert AlertEngine().history == ()


def test_invalid_zone_configuration_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least three"):
        RestrictedZone(
            id="too-small",
            name="Invalid",
            boundary=(Coordinates(0, 0), Coordinates(1, 1)),
        )

    with pytest.raises(ValueError, match="unique"):
        SecurityEngine(zones=[make_zone(), make_zone()])

    with pytest.raises(ValueError, match="Unknown suspicious"):
        SecurityEngine(
            zones=[make_zone()],
            suspicious_vehicle_zone_ids=["missing-zone"],
        )

    with pytest.raises(ValueError, match="non-zero area"):
        RestrictedZone(
            id="collinear",
            name="Collinear",
            boundary=(
                Coordinates(0, 0),
                Coordinates(1, 1),
                Coordinates(2, 2),
            ),
        )

    with pytest.raises(ValueError, match="repeated vertices"):
        RestrictedZone(
            id="repeated",
            name="Repeated",
            boundary=(
                Coordinates(0, 0),
                Coordinates(0, 10),
                Coordinates(10, 10),
                Coordinates(0, 10),
            ),
        )

    with pytest.raises(ValueError, match="self-intersect"):
        RestrictedZone(
            id="bow-tie",
            name="Self-intersecting",
            boundary=(
                Coordinates(0, 0),
                Coordinates(10, 10),
                Coordinates(0, 10),
                Coordinates(10, 0),
            ),
        )

    with pytest.raises(ValueError, match="finite"):
        Coordinates(float("nan"), 1)


def test_alert_acknowledgement_is_utc_and_idempotent() -> None:
    alerts = AlertEngine()
    alert = alerts.create_alert(
        ["event-1"],
        BASE_TIME,
        "INFO",
        "Information",
    )
    acknowledged_at = datetime(2026, 1, 1, 7, 0, 0)

    first_result = alerts.acknowledge(alert.id, acknowledged_at)
    second_result = alerts.acknowledge(
        alert.id,
        BASE_TIME + timedelta(hours=1),
    )

    assert first_result is alert
    assert second_result is alert
    assert alert.acknowledged
    assert alert.acknowledged_at == acknowledged_at.replace(tzinfo=timezone.utc)
