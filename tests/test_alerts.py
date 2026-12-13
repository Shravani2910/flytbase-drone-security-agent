"""Tests for alert identity, correlation, acknowledgement, and lifecycle."""

from datetime import datetime, timedelta, timezone

from core.alert_engine import AlertEngine
from core.event_engine import EventEngine
from core.models import Coordinates, Detection, SecurityAlert, Severity
from core.security_engine import SecurityEngine


BASE_TIME = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


def test_distinct_incidents_with_same_track_correlation_are_not_merged() -> None:
    engine = AlertEngine(correlation_window_seconds=60)

    first = engine.create_alert(
        ["event-1"],
        BASE_TIME,
        Severity.HIGH,
        "First visit",
        incident_key="zone-A:visit-1",
        correlation_key="person:track-1",
    )
    second = engine.create_alert(
        ["event-2"],
        BASE_TIME + timedelta(seconds=1),
        Severity.HIGH,
        "Second visit",
        incident_key="zone-B:visit-1",
        correlation_key="person:track-1",
    )

    assert second is not first
    assert engine.history == (first, second)
    assert first.event_ids == ["event-1"]
    assert second.event_ids == ["event-2"]


def test_same_incident_key_updates_one_alert_and_retains_acknowledgement() -> None:
    engine = AlertEngine()
    first = engine.create_alert(
        ["event-1"],
        BASE_TIME,
        Severity.MEDIUM,
        "Loitering",
        incident_key="loiter:visit-1",
    )
    engine.acknowledge(first.id, BASE_TIME)

    updated = engine.create_alert(
        ["event-2"],
        BASE_TIME + timedelta(hours=1),
        Severity.HIGH,
        "Related event",
        incident_key="loiter:visit-1",
    )

    assert updated is first
    assert engine.history == (first,)
    assert first.acknowledged
    assert first.event_ids == ["event-1", "event-2"]
    assert first.severity == Severity.HIGH


def test_new_incident_after_acknowledgement_gets_new_unacknowledged_alert() -> None:
    engine = AlertEngine(correlation_window_seconds=60)
    acknowledged = engine.create_alert(
        ["event-1"],
        BASE_TIME,
        Severity.HIGH,
        "First intrusion",
        incident_key="zone-A:visit-1",
        correlation_key="person:track-1",
    )
    engine.acknowledge(acknowledged.id, BASE_TIME)

    future_incident = engine.create_alert(
        ["event-2"],
        BASE_TIME + timedelta(seconds=1),
        Severity.HIGH,
        "New intrusion",
        incident_key="zone-A:visit-2",
        correlation_key="person:track-1",
    )

    assert future_incident is not acknowledged
    assert engine.history == (acknowledged, future_incident)
    assert acknowledged.acknowledged
    assert not future_incident.acknowledged
    assert acknowledged.event_ids == ["event-1"]


def test_correlation_window_includes_exact_boundary_but_not_after() -> None:
    engine = AlertEngine(correlation_window_seconds=10)
    first = engine.create_alert(
        ["event-1"],
        BASE_TIME,
        Severity.INFO,
        "First observation",
        correlation_key="feed-1",
    )
    at_boundary = engine.create_alert(
        ["event-2"],
        BASE_TIME + timedelta(seconds=10),
        Severity.LOW,
        "At boundary",
        correlation_key="feed-1",
    )
    outside_window = engine.create_alert(
        ["event-3"],
        BASE_TIME + timedelta(seconds=20, microseconds=1),
        Severity.LOW,
        "Outside boundary",
        correlation_key="feed-1",
    )

    assert at_boundary is first
    assert outside_window is not first
    assert len(engine.history) == 2


def test_out_of_order_correlation_uses_all_recorded_timestamps() -> None:
    engine = AlertEngine(correlation_window_seconds=60)
    first = engine.create_alert(
        ["event-0"],
        BASE_TIME,
        Severity.INFO,
        "t0",
        correlation_key="track-1",
    )
    assert engine.create_alert(
        ["event-50"],
        BASE_TIME + timedelta(seconds=50),
        Severity.INFO,
        "t50",
        correlation_key="track-1",
    ) is first
    assert engine.create_alert(
        ["event-100"],
        BASE_TIME + timedelta(seconds=100),
        Severity.INFO,
        "t100",
        correlation_key="track-1",
    ) is first

    late = engine.create_alert(
        ["event-10"],
        BASE_TIME + timedelta(seconds=10),
        Severity.INFO,
        "late t10",
        correlation_key="track-1",
    )

    assert late is first
    assert len(engine.history) == 1
    assert set(first.event_ids) == {"event-0", "event-50", "event-100", "event-10"}


def test_track_termination_and_reuse_creates_distinct_alert_lifecycle() -> None:
    event_engine = EventEngine()
    security_engine = SecurityEngine(loitering_threshold_seconds=10)

    first_detection = Detection(
        object_type="person",
        frame_id="first-frame",
        timestamp=BASE_TIME,
        confidence=0.9,
        track_id="reused-track",
    )
    first_event = event_engine.process_detections([first_detection])[0]
    security_engine.evaluate([first_event])

    threshold_detection = Detection(
        object_type="person",
        frame_id="threshold-frame",
        timestamp=BASE_TIME + timedelta(seconds=10),
        confidence=0.9,
        track_id="reused-track",
    )
    event_engine.process_detections([threshold_detection])
    first_alert = security_engine.evaluate([first_event])[0]
    security_engine.alert_engine.acknowledge(first_alert.id, BASE_TIME)

    event_engine.end_track("reused-track")
    security_engine.end_track("reused-track")
    event_engine.process_detections([threshold_detection])
    assert first_event.detection_count == 2

    second_detection = Detection(
        object_type="person",
        frame_id="second-visit-frame",
        timestamp=BASE_TIME + timedelta(seconds=20),
        confidence=0.9,
        track_id="reused-track",
    )
    second_event = event_engine.process_detections([second_detection])[-1]
    assert second_event.id != first_event.id
    security_engine.evaluate([second_event])

    second_threshold_detection = Detection(
        object_type="person",
        frame_id="second-threshold-frame",
        timestamp=BASE_TIME + timedelta(seconds=30),
        confidence=0.9,
        track_id="reused-track",
    )
    event_engine.process_detections([second_threshold_detection])
    alert_history = security_engine.evaluate([second_event])

    assert len(alert_history) == 2
    assert alert_history[0] is first_alert
    assert alert_history[0].acknowledged
    assert alert_history[1] is not first_alert
    assert not alert_history[1].acknowledged


def test_security_alert_invalid_severity_message_includes_info() -> None:
    try:
        SecurityAlert(
            event_ids=["event-1"],
            timestamp=BASE_TIME,
            severity="urgent",
            description="Invalid severity",
        )
    except ValueError as exc:
        assert "INFO" in str(exc)
    else:
        raise AssertionError("Invalid severity should fail validation")