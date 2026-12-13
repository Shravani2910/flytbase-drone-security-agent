"""Convert detections into deduplicated, trackable security events."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from copy import deepcopy
from datetime import timedelta
from math import atan2, cos, radians, sin, sqrt

from .models import Coordinates, Detection, ObjectType, SecurityEvent


def _as_detection(value: Detection | object) -> Detection:
    if not isinstance(value, Detection):
        raise TypeError("detections must contain Detection objects")
    return value


def _distance_meters(first: Coordinates, second: Coordinates) -> float:
    """Return the approximate distance between two coordinates."""
    earth_radius = 6_371_000.0
    latitude_1 = radians(first.latitude)
    latitude_2 = radians(second.latitude)
    delta_latitude = radians(second.latitude - first.latitude)
    delta_longitude = radians(second.longitude - first.longitude)
    haversine = (
        sin(delta_latitude / 2) ** 2
        + cos(latitude_1)
        * cos(latitude_2)
        * sin(delta_longitude / 2) ** 2
    )
    haversine = min(1.0, max(0.0, haversine))
    return earth_radius * 2 * atan2(sqrt(haversine), sqrt(1 - haversine))


class EventEngine:
    """Process detections while tracking related events across frames.

    Explicit track IDs provide the strongest identity signal. Without one,
    matching uses proximity and time only; that heuristic cannot reliably
    distinguish nearby or crossing objects.
    """

    def __init__(
        self,
        tracking_window_seconds: float = 30.0,
        max_coordinate_distance_meters: float = 100.0,
    ) -> None:
        if tracking_window_seconds < 0:
            raise ValueError("tracking_window_seconds cannot be negative")
        if max_coordinate_distance_meters < 0:
            raise ValueError("max_coordinate_distance_meters cannot be negative")
        self.tracking_window = timedelta(seconds=tracking_window_seconds)
        self.max_coordinate_distance = max_coordinate_distance_meters
        self.events: list[SecurityEvent] = []
        self._processed_detection_ids: set[str] = set()
        self._events_by_track_id: dict[tuple[ObjectType, str], SecurityEvent] = {}

    def add_existing_events(self, events: Iterable[SecurityEvent]) -> None:
        """Copy initial events into engine state and rebuild its registries."""
        for event in events:
            if not isinstance(event, SecurityEvent):
                raise TypeError("existing_events must contain SecurityEvent objects")
            copied_event = deepcopy(event)
            self.events.append(copied_event)
            self._processed_detection_ids.update(copied_event.detection_ids)
            if copied_event.track_id is not None:
                self._events_by_track_id[
                    (copied_event.object_type, copied_event.track_id)
                ] = copied_event

    def process_detections(
        self,
        detections: Iterable[Detection] | None,
    ) -> list[SecurityEvent]:
        """Convert detections to events and return the engine's event collection."""
        if detections is None:
            return list(self.events)
        if isinstance(detections, (str, bytes, dict)):
            raise TypeError("detections must be an iterable of Detection objects")

        try:
            values = list(detections)
        except TypeError as exc:
            raise TypeError("detections must be an iterable of Detection objects") from exc

        for raw_detection in values:
            detection = _as_detection(raw_detection)
            if detection.object_type not in (
                ObjectType.PERSON,
                ObjectType.VEHICLE,
            ):
                raise ValueError("Only person and vehicle detections are supported")
            if detection.id in self._processed_detection_ids:
                continue

            related = self._find_related_event(detection)
            if related is not None:
                if detection.frame_id not in related.related_frame_ids:
                    related.related_frame_ids.append(detection.frame_id)
                related.detection_ids.append(detection.id)
                related.detection_count += 1
                related.confidence = max(related.confidence, detection.confidence)
                if detection.timestamp >= related.timestamp:
                    related.timestamp = detection.timestamp
                    related.coordinates = (
                        detection.coordinates
                        if isinstance(detection.coordinates, Coordinates)
                        else None
                    )
                    related.location = detection.location
                if related.track_id is None and detection.track_id is not None:
                    related.track_id = detection.track_id
                if related.track_id is not None:
                    self._events_by_track_id[
                        (related.object_type, related.track_id)
                    ] = related
                self._processed_detection_ids.add(detection.id)
                continue

            description = detection.description or (
                f"{detection.object_type.value.capitalize()} detected"
            )
            event = SecurityEvent(
                object_type=detection.object_type,
                frame_id=detection.frame_id,
                timestamp=detection.timestamp,
                description=description,
                confidence=detection.confidence,
                location=detection.location,
                coordinates=(
                    detection.coordinates
                    if isinstance(detection.coordinates, Coordinates)
                    else None
                ),
                track_id=detection.track_id,
                detection_ids=[detection.id],
            )
            self.events.append(event)
            self._processed_detection_ids.add(detection.id)
            if event.track_id is not None:
                self._events_by_track_id[
                    (event.object_type, event.track_id)
                ] = event

        return list(self.events)

    def _find_related_event(self, detection: Detection) -> SecurityEvent | None:
        if detection.track_id is not None:
            return self._events_by_track_id.get(
                (detection.object_type, detection.track_id)
            )

        candidates: list[tuple[float, SecurityEvent]] = []
        for event in reversed(self.events):
            if event.object_type != detection.object_type:
                continue
            if abs(detection.timestamp - event.timestamp) > self.tracking_window:
                continue
            if detection.frame_id in event.related_frame_ids:
                continue
            if (
                isinstance(detection.coordinates, Coordinates)
                and isinstance(event.coordinates, Coordinates)
            ):
                distance = _distance_meters(detection.coordinates, event.coordinates)
                if distance <= self.max_coordinate_distance:
                    candidates.append((distance, event))

        if not candidates:
            return None
        candidates.sort(key=lambda candidate: candidate[0])
        if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
            return None
        return candidates[0][1]

    def clear(self) -> None:
        """Clear events and all identity registries."""
        self.events.clear()
        self._processed_detection_ids.clear()
        self._events_by_track_id.clear()

    def end_track(self, track_id: str) -> None:
        """End active identity mappings while preserving detection replay history.

        A later detection with this track ID starts a new event lifecycle. Its
        detection ID is still checked against the processed-ID registry.
        """
        if not isinstance(track_id, str) or not track_id.strip():
            raise ValueError("track_id must be a non-empty string")
        normalized_track_id = track_id.strip()
        for key in list(self._events_by_track_id):
            if key[1] == normalized_track_id:
                del self._events_by_track_id[key]


def convert_detections_to_events(
    detections: Iterable[Detection] | None,
    tracking_window_seconds: float = 30.0,
) -> list[SecurityEvent]:
    """Convenience function for stateless conversion of detections."""
    engine = EventEngine(tracking_window_seconds=tracking_window_seconds)
    return engine.process_detections(detections)


def process_detections(
    detections: Iterable[Detection] | None,
    existing_events: Sequence[SecurityEvent] | None = None,
    tracking_window_seconds: float = 30.0,
) -> list[SecurityEvent]:
    """Process detections, optionally starting from existing events."""
    engine = EventEngine(tracking_window_seconds=tracking_window_seconds)
    if existing_events is not None:
        if isinstance(existing_events, (str, bytes)):
            raise TypeError("existing_events must contain SecurityEvent objects")
        engine.add_existing_events(existing_events)
    return engine.process_detections(detections)