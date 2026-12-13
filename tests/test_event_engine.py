"""Tests for Phase 1 data and event processing foundations."""

from datetime import datetime, timedelta, timezone

import pytest

from core.event_engine import (
    EventEngine,
    convert_detections_to_events,
    process_detections,
)
from core.models import (
    Coordinates,
    Detection,
    ObjectType,
    SecurityEvent,
    TelemetryPoint,
    VideoFrame,
)
from core.telemetry import associate_telemetry_with_frames, normalize_telemetry


def make_detection(
    object_type: str,
    frame_id: str = "frame-1",
    timestamp: datetime | None = None,
    coordinates: Coordinates | None = None,
    track_id: str | None = None,
    location: str | None = "Main Gate",
    confidence: float = 0.92,
) -> Detection:
    return Detection(
        object_type=object_type,
        frame_id=frame_id,
        timestamp=timestamp or datetime(2026, 1, 1, 12, 0, 0),
        confidence=confidence,
        coordinates=coordinates,
        location=location,
        description=f"{object_type.title()} detected",
        track_id=track_id,
    )


def test_person_detection_creates_structured_event() -> None:
    event = convert_detections_to_events([make_detection("person")])[0]

    assert event.object_type == ObjectType.PERSON
    assert event.frame_id == "frame-1"
    assert event.timestamp == datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    assert event.location == "Main Gate"
    assert event.related_frame_ids == ["frame-1"]


def test_vehicle_detection_creates_structured_event() -> None:
    event = convert_detections_to_events([make_detection("vehicle")])[0]

    assert event.object_type == ObjectType.VEHICLE
    assert event.description == "Vehicle detected"


def test_empty_detection_input_is_safe() -> None:
    assert convert_detections_to_events([]) == []
    assert convert_detections_to_events(None) == []


def test_invalid_detection_input_is_rejected() -> None:
    with pytest.raises(TypeError):
        convert_detections_to_events(["not a detection"])

    with pytest.raises(ValueError):
        Detection(
            object_type="drone",
            frame_id="frame-1",
            timestamp=datetime(2026, 1, 1),
            confidence=0.9,
        )


def test_identical_detection_is_idempotent_within_one_batch() -> None:
    timestamp = datetime(2026, 1, 1, 12, 0, 0)
    engine = EventEngine(tracking_window_seconds=30)
    first = make_detection("person", "frame-1", timestamp)
    duplicate = make_detection("person", "frame-1", timestamp)

    events = engine.process_detections([first, duplicate])

    assert len(events) == 1
    assert events[0].detection_count == 1
    assert events[0].related_frame_ids == ["frame-1"]


def test_related_events_are_tracked_across_multiple_frames() -> None:
    timestamp = datetime(2026, 1, 1, 12, 0, 0)
    engine = EventEngine(tracking_window_seconds=30)

    events = engine.process_detections([
        make_detection(
            "person", "frame-1", timestamp, Coordinates(12.9716, 77.5946)
        ),
        make_detection(
            "person",
            "frame-2",
            timestamp + timedelta(seconds=10),
            Coordinates(12.97161, 77.5946),
        ),
    ])

    assert len(events) == 1
    assert events[0].related_frame_ids == ["frame-1", "frame-2"]
    assert events[0].detection_count == 2


def test_timestamp_is_parsed_and_telemetry_associated() -> None:
    frame = VideoFrame(id="frame-1", timestamp="2026-01-01T12:00:02Z")
    telemetry = normalize_telemetry([
        {
            "timestamp": "2026-01-01T12:00:00Z",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "altitude": 25,
            "location": "Main Gate",
        }
    ])

    associated = associate_telemetry_with_frames(telemetry, [frame], 5)

    assert len(associated) == 1
    point = associated["frame-1"]
    assert isinstance(point, TelemetryPoint)
    assert point.altitude == 25


def test_invalid_telemetry_is_rejected() -> None:
    with pytest.raises(ValueError):
        normalize_telemetry([{
            "timestamp": "2026-01-01T12:00:00Z",
            "latitude": 91,
            "longitude": 77,
            "altitude": 25,
        }])

    with pytest.raises(ValueError):
        normalize_telemetry([{
            "timestamp": "2026-01-01T12:00:00Z",
            "latitude": 12,
            "longitude": 77,
            "altitude": -1,
        }])


def test_invalid_coordinates_are_rejected() -> None:
    with pytest.raises(ValueError):
        Coordinates(latitude=91, longitude=77)


def test_reprocessing_detection_in_separate_calls_is_idempotent() -> None:
    engine = EventEngine()
    detection = make_detection("person")

    first_result = engine.process_detections([detection])
    event_id = first_result[0].id
    second_result = engine.process_detections([detection])

    assert len(second_result) == 1
    assert second_result[0].id == event_id
    assert second_result[0].detection_count == 1


def test_existing_events_restore_detection_idempotency_registry() -> None:
    detection = make_detection("person")
    first_result = process_detections([detection])

    second_result = process_detections(
        [detection],
        existing_events=first_result,
    )

    assert len(second_result) == 1
    assert second_result[0].id == first_result[0].id
    assert second_result[0].detection_count == 1


def test_event_id_is_stable_for_explicitly_tracked_incident() -> None:
    engine = EventEngine()
    first = make_detection("person", "frame-1", track_id="person-7")
    event_id = engine.process_detections([first])[0].id

    event = engine.process_detections([
        make_detection(
            "person",
            "frame-2",
            datetime(2026, 1, 1, 12, 0, 10),
            track_id="person-7",
        )
    ])[0]

    assert event.id == event_id
    assert event.detection_count == 2


def test_default_detection_id_is_stable_for_identical_payloads() -> None:
    assert make_detection("person").id == make_detection("person").id


def test_different_objects_in_same_frame_are_not_merged() -> None:
    engine = EventEngine(max_coordinate_distance_meters=100)
    timestamp = datetime(2026, 1, 1, 12, 0, 0)

    events = engine.process_detections([
        make_detection(
            "person", "frame-1", timestamp, Coordinates(12.9716, 77.5946)
        ),
        make_detection(
            "person", "frame-1", timestamp, Coordinates(12.97161, 77.5946)
        ),
    ])

    assert len(events) == 2
    assert all(event.detection_count == 1 for event in events)


def test_explicit_track_id_matches_across_frames_without_coordinates() -> None:
    engine = EventEngine()

    events = engine.process_detections([
        make_detection("vehicle", "frame-1", track_id="vehicle-12"),
        make_detection(
            "vehicle",
            "frame-2",
            datetime(2026, 1, 1, 12, 0, 5),
            track_id="vehicle-12",
        ),
    ])

    assert len(events) == 1
    assert events[0].related_frame_ids == ["frame-1", "frame-2"]
    assert events[0].detection_count == 2


def test_related_frame_ids_remain_unique_for_same_tracked_frame() -> None:
    engine = EventEngine()

    events = engine.process_detections([
        make_detection("person", "frame-1", track_id="person-7", confidence=0.9),
        make_detection("person", "frame-1", track_id="person-7", confidence=0.8),
    ])

    assert len(events) == 1
    assert events[0].detection_count == 2
    assert events[0].related_frame_ids == ["frame-1"]


def test_matching_updates_latest_coordinates_and_location() -> None:
    engine = EventEngine()
    events = engine.process_detections([
        make_detection(
            "person",
            "frame-1",
            coordinates=Coordinates(12.9716, 77.5946),
            location="North entrance",
        ),
        make_detection(
            "person",
            "frame-2",
            datetime(2026, 1, 1, 12, 0, 5),
            Coordinates(12.97161, 77.5946),
            location="South entrance",
        ),
    ])

    assert len(events) == 1
    assert events[0].coordinates == Coordinates(12.97161, 77.5946)
    assert events[0].location == "South entrance"


@pytest.mark.parametrize("altitude", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_altitude_is_rejected(altitude: float) -> None:
    with pytest.raises(ValueError, match="altitude must be finite"):
        TelemetryPoint(
            timestamp=datetime(2026, 1, 1),
            latitude=12,
            longitude=77,
            altitude=altitude,
        )


@pytest.mark.parametrize("confidence", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_detection_confidence_is_rejected(confidence: float) -> None:
    with pytest.raises(ValueError, match="confidence"):
        make_detection("person", confidence=confidence)


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [(float("nan"), 77), (12, float("inf"))],
)
def test_non_finite_telemetry_coordinates_are_rejected(
    latitude: float, longitude: float
) -> None:
    with pytest.raises(ValueError, match="must be finite"):
        TelemetryPoint(
            timestamp=datetime(2026, 1, 1),
            latitude=latitude,
            longitude=longitude,
            altitude=20,
        )


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [
        (91, 77),
        (-91, 77),
        (12, 181),
        (12, -181),
        (float("inf"), 77),
        (float("nan"), 77),
    ],
)
def test_invalid_latitude_and_longitude_are_rejected(
    latitude: float, longitude: float
) -> None:
    with pytest.raises(ValueError):
        Coordinates(latitude=latitude, longitude=longitude)


def test_naive_and_aware_timestamps_normalize_to_utc_for_matching() -> None:
    frame = VideoFrame(id="frame-utc", timestamp=datetime(2026, 1, 1, 12, 0, 0))
    point = TelemetryPoint(
        timestamp="2026-01-01T14:00:00+02:00",
        latitude=12,
        longitude=77,
        altitude=20,
    )

    assert frame.timestamp == datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    assert point.timestamp == frame.timestamp
    assert associate_telemetry_with_frames([point], [frame], 0) == {"frame-utc": point}
    assert make_detection("person").timestamp.tzinfo == timezone.utc


def test_malformed_timestamp_raises_clear_value_error() -> None:
    with pytest.raises(ValueError, match="Invalid ISO-8601 timestamp"):
        VideoFrame(id="frame-bad-time", timestamp="not-a-timestamp")


def test_missing_coordinate_mapping_key_raises_value_error() -> None:
    with pytest.raises(ValueError, match="Coordinates mapping must contain"):
        Detection(
            object_type="person",
            frame_id="frame-1",
            timestamp=datetime(2026, 1, 1),
            confidence=0.9,
            coordinates={"latitude": 12},
        )


def test_duplicate_telemetry_frame_ids_are_rejected() -> None:
    frame = VideoFrame(id="frame-1", timestamp=datetime(2026, 1, 1))

    with pytest.raises(ValueError, match="Duplicate frame ID"):
        associate_telemetry_with_frames([], [frame, frame])


def test_empty_telemetry_and_out_of_window_points_return_no_associations() -> None:
    frame = VideoFrame(id="frame-1", timestamp=datetime(2026, 1, 1, 12))

    assert associate_telemetry_with_frames([], [frame]) == {}
    assert associate_telemetry_with_frames(
        [
            TelemetryPoint(
                timestamp=datetime(2026, 1, 1, 12, 1),
                latitude=12,
                longitude=77,
                altitude=20,
            )
        ],
        [frame],
        max_difference_seconds=5,
    ) == {}


def test_equidistant_telemetry_uses_input_order() -> None:
    frame = VideoFrame(id="frame-1", timestamp=datetime(2026, 1, 1, 12))
    first = TelemetryPoint(
        timestamp=datetime(2026, 1, 1, 12, 0, 2),
        latitude=12,
        longitude=77,
        altitude=20,
    )
    second = TelemetryPoint(
        timestamp=datetime(2026, 1, 1, 11, 59, 58),
        latitude=12,
        longitude=77,
        altitude=20,
    )

    assert associate_telemetry_with_frames([first, second], [frame], 2)[
        "frame-1"
    ] is first


def test_clear_resets_detection_and_track_registries() -> None:
    engine = EventEngine()
    engine.process_detections([
        make_detection("person", "frame-1", track_id="person-7")
    ])
    engine.clear()

    events = engine.process_detections([
        make_detection("person", "frame-2", track_id="person-7")
    ])

    assert len(events) == 1
    assert events[0].frame_id == "frame-2"
    assert events[0].detection_count == 1


def test_ending_track_starts_new_event_lifecycle_but_keeps_replay_registry() -> None:
    engine = EventEngine()
    first_detection = make_detection(
        "person",
        "frame-1",
        datetime(2026, 1, 1, 12, 0, 0),
        track_id="person-reused",
    )
    first_event = engine.process_detections([first_detection])[0]
    engine.end_track("person-reused")

    replay_result = engine.process_detections([first_detection])
    assert replay_result[0] is first_event
    assert first_event.detection_count == 1

    next_detection = make_detection(
        "person",
        "frame-2",
        datetime(2026, 1, 1, 12, 0, 10),
        track_id="person-reused",
    )
    next_event = engine.process_detections([next_detection])[-1]

    assert next_event is not first_event
    assert next_event.id != first_event.id
    assert next_event.detection_count == 1
    assert first_event.detection_count == 1


def test_ending_unknown_or_invalid_track_id() -> None:
    engine = EventEngine()

    engine.end_track("not-active")
    with pytest.raises(ValueError, match="track_id"):
        engine.end_track("")


def test_existing_events_are_copied_before_processing() -> None:
    existing = SecurityEvent(
        object_type="person",
        frame_id="frame-1",
        timestamp=datetime(2026, 1, 1, 12),
        description="Person detected",
        track_id="person-7",
    )
    original_frame_ids = list(existing.related_frame_ids)
    original_event_id = existing.id

    processed = process_detections(
        [
            make_detection(
                "person",
                "frame-2",
                datetime(2026, 1, 1, 12, 0, 5),
                track_id="person-7",
            )
        ],
        existing_events=[existing],
    )

    assert len(processed) == 1
    assert processed[0] is not existing
    assert processed[0].id == original_event_id
    assert processed[0].detection_count == 2
    assert processed[0].related_frame_ids == ["frame-1", "frame-2"]
    assert existing.detection_count == 1
    assert existing.related_frame_ids == original_frame_ids
