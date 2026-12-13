"""Tests for coordinated track termination across processing engines."""

from datetime import datetime, timedelta, timezone

import pytest

from core.event_engine import EventEngine
from core.models import Coordinates, Detection, ObjectType
from core.security_engine import RestrictedZone, SecurityEngine
from core.track_lifecycle import TrackLifecycleCoordinator


BASE_TIME = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


def make_detection(frame_id: str, offset_seconds: int = 0) -> Detection:
    return Detection(
        object_type=ObjectType.PERSON,
        frame_id=frame_id,
        timestamp=BASE_TIME + timedelta(seconds=offset_seconds),
        confidence=0.9,
        coordinates=Coordinates(5, 5),
        track_id="track-1",
    )


def make_engines() -> tuple[EventEngine, SecurityEngine]:
    zone = RestrictedZone(
        id="zone-1",
        name="Configured test zone",
        boundary=(
            Coordinates(0, 0),
            Coordinates(0, 10),
            Coordinates(10, 10),
            Coordinates(10, 0),
        ),
    )
    return EventEngine(), SecurityEngine(zones=[zone])


def test_coordinated_termination_updates_both_engines_and_is_repeatable() -> None:
    event_engine, security_engine = make_engines()
    event = event_engine.process_detections([make_detection("frame-1")])[0]
    security_engine.evaluate([event])
    coordinator = TrackLifecycleCoordinator(event_engine, security_engine)

    coordinator.end_track(" track-1 ")
    coordinator.end_track("track-1")

    assert (ObjectType.PERSON, "track-1") not in event_engine._events_by_track_id
    assert (ObjectType.PERSON, "track-1") not in security_engine._tracks
    assert event in event_engine.events
    assert len(security_engine.alert_engine.history) == 1


def test_invalid_track_id_is_rejected_before_either_engine_changes() -> None:
    event_engine, security_engine = make_engines()
    event = event_engine.process_detections([make_detection("frame-1")])[0]
    security_engine.evaluate([event])
    coordinator = TrackLifecycleCoordinator(event_engine, security_engine)

    with pytest.raises(ValueError, match="track_id"):
        coordinator.end_track(" ")

    assert (ObjectType.PERSON, "track-1") in event_engine._events_by_track_id
    assert (ObjectType.PERSON, "track-1") in security_engine._tracks


def test_event_engine_failure_is_propagated_without_reporting_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    event_engine, security_engine = make_engines()
    event = event_engine.process_detections([make_detection("frame-1")])[0]
    security_engine.evaluate([event])
    coordinator = TrackLifecycleCoordinator(event_engine, security_engine)

    def fail(_track_id: str) -> None:
        raise RuntimeError("event engine failure")

    monkeypatch.setattr(event_engine, "end_track", fail)

    with pytest.raises(RuntimeError, match="event engine failure"):
        coordinator.end_track("track-1")

    assert (ObjectType.PERSON, "track-1") in event_engine._events_by_track_id
    assert (ObjectType.PERSON, "track-1") in security_engine._tracks


def test_retry_after_security_engine_failure_completes_both_terminations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    event_engine, security_engine = make_engines()
    event = event_engine.process_detections([make_detection("frame-1")])[0]
    security_engine.evaluate([event])
    coordinator = TrackLifecycleCoordinator(event_engine, security_engine)
    original_end_track = security_engine.end_track
    calls = 0

    def fail_once(track_id: str) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("security engine failure")
        original_end_track(track_id)

    monkeypatch.setattr(security_engine, "end_track", fail_once)

    with pytest.raises(RuntimeError, match="security engine failure"):
        coordinator.end_track("track-1")

    assert (ObjectType.PERSON, "track-1") not in event_engine._events_by_track_id
    assert (ObjectType.PERSON, "track-1") in security_engine._tracks

    coordinator.end_track("track-1")

    assert (ObjectType.PERSON, "track-1") not in event_engine._events_by_track_id
    assert (ObjectType.PERSON, "track-1") not in security_engine._tracks


def test_reuse_after_coordinated_end_creates_new_event_and_incident() -> None:
    event_engine, security_engine = make_engines()
    coordinator = TrackLifecycleCoordinator(event_engine, security_engine)

    first_detection = make_detection("first-frame")
    first_event = event_engine.process_detections([first_detection])[0]
    first_alerts = security_engine.evaluate([first_event])
    first_alert = first_alerts[0]

    coordinator.end_track("track-1")
    replayed = event_engine.process_detections([first_detection])
    assert replayed == [first_event]
    assert first_event.detection_count == 1

    next_event = event_engine.process_detections([
        make_detection("next-frame", 10)
    ])[-1]
    assert next_event.id != first_event.id
    assert next_event.detection_count == 1

    alert_history = security_engine.evaluate([next_event])

    assert len(alert_history) == 2
    assert alert_history[0] is first_alert
    assert alert_history[1] is not first_alert
    assert alert_history[1].event_ids == [next_event.id]
