"""Deterministic security rules over supplied security events.

This module makes no detections and does not perform LLM reasoning. It applies
configured rules only to event data provided by the caller.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import isfinite

from .alert_engine import AlertEngine
from .models import Coordinates, ObjectType, SecurityAlert, SecurityEvent, Severity


_DEFAULT_SEVERITIES = {
    "person_loitering": Severity.MEDIUM,
    "restricted_area_intrusion": Severity.HIGH,
    "suspicious_vehicle": Severity.HIGH,
}


def _normalize_object_type(value: ObjectType | str) -> ObjectType:
    if isinstance(value, ObjectType):
        return value
    try:
        return ObjectType(str(value).lower())
    except ValueError as exc:
        raise ValueError("Zone object types must be 'person' or 'vehicle'") from exc


def _orientation(first: Coordinates, second: Coordinates, third: Coordinates) -> float:
    return (
        (second.longitude - first.longitude)
        * (third.latitude - first.latitude)
        - (second.latitude - first.latitude)
        * (third.longitude - first.longitude)
    )


def _on_segment(
    first: Coordinates,
    second: Coordinates,
    point: Coordinates,
) -> bool:
    return (
        min(first.longitude, second.longitude) - 1e-12
        <= point.longitude
        <= max(first.longitude, second.longitude) + 1e-12
        and min(first.latitude, second.latitude) - 1e-12
        <= point.latitude
        <= max(first.latitude, second.latitude) + 1e-12
    )


def _segments_intersect(
    first_start: Coordinates,
    first_end: Coordinates,
    second_start: Coordinates,
    second_end: Coordinates,
) -> bool:
    epsilon = 1e-12
    orientations = (
        _orientation(first_start, first_end, second_start),
        _orientation(first_start, first_end, second_end),
        _orientation(second_start, second_end, first_start),
        _orientation(second_start, second_end, first_end),
    )
    first, second, third, fourth = orientations
    if (
        ((first > epsilon and second < -epsilon) or (first < -epsilon and second > epsilon))
        and ((third > epsilon and fourth < -epsilon) or (third < -epsilon and fourth > epsilon))
    ):
        return True
    return (
        abs(first) <= epsilon and _on_segment(first_start, first_end, second_start)
    ) or (
        abs(second) <= epsilon and _on_segment(first_start, first_end, second_end)
    ) or (
        abs(third) <= epsilon and _on_segment(second_start, second_end, first_start)
    ) or (
        abs(fourth) <= epsilon and _on_segment(second_start, second_end, first_end)
    )


@dataclass(frozen=True)
class RestrictedZone:
    """A configured polygonal restricted zone in latitude/longitude order."""

    id: str
    name: str
    boundary: tuple[Coordinates, ...]
    object_types: tuple[ObjectType | str, ...] = (
        ObjectType.PERSON,
        ObjectType.VEHICLE,
    )

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("Zone ID must be a non-empty string")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Zone name must be a non-empty string")
        try:
            boundary = tuple(self.boundary)
        except TypeError as exc:
            raise ValueError(
                "Zone boundary must contain at least three Coordinates"
            ) from exc
        if len(boundary) < 3 or any(
            not isinstance(point, Coordinates) for point in boundary
        ):
            raise ValueError("Zone boundary must contain at least three Coordinates")
        vertices = {(point.latitude, point.longitude) for point in boundary}
        if len(vertices) != len(boundary):
            raise ValueError("Zone boundary cannot contain repeated vertices")
        edge_count = len(boundary)
        for first_index in range(edge_count):
            first_start = boundary[first_index]
            first_end = boundary[(first_index + 1) % edge_count]
            for second_index in range(first_index + 1, edge_count):
                if (
                    second_index == first_index + 1
                    or (first_index == 0 and second_index == edge_count - 1)
                ):
                    continue
                second_start = boundary[second_index]
                second_end = boundary[(second_index + 1) % edge_count]
                if _segments_intersect(
                    first_start,
                    first_end,
                    second_start,
                    second_end,
                ):
                    raise ValueError("Zone boundary cannot self-intersect")
        twice_area = sum(
            boundary[index].longitude
            * boundary[(index + 1) % edge_count].latitude
            - boundary[(index + 1) % edge_count].longitude
            * boundary[index].latitude
            for index in range(edge_count)
        )
        if abs(twice_area) <= 1e-12:
            raise ValueError("Zone boundary must enclose non-zero area")
        normalized_types = tuple(
            dict.fromkeys(_normalize_object_type(value) for value in self.object_types)
        )
        if not normalized_types:
            raise ValueError("Zone must restrict at least one object type")
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "name", self.name.strip())
        object.__setattr__(self, "boundary", boundary)
        object.__setattr__(self, "object_types", normalized_types)


@dataclass
class _TrackState:
    first_seen: datetime
    last_seen: datetime
    lifecycle_id: str
    seen_event_ids: set[str] = field(default_factory=set)
    zone_ids: set[str] = field(default_factory=set)
    zone_entry_counts: dict[str, int] = field(default_factory=dict)
    zone_incident_keys: dict[str, str] = field(default_factory=dict)


def _point_in_zone(point: Coordinates, boundary: tuple[Coordinates, ...]) -> bool:
    """Return whether a point is inside or on the edge of a polygon."""
    inside = False
    previous = boundary[-1]
    for current in boundary:
        cross = (
            (point.longitude - previous.longitude)
            * (current.latitude - previous.latitude)
            - (point.latitude - previous.latitude)
            * (current.longitude - previous.longitude)
        )
        if (
            abs(cross) <= 1e-12
            and min(previous.longitude, current.longitude) - 1e-12
            <= point.longitude
            <= max(previous.longitude, current.longitude) + 1e-12
            and min(previous.latitude, current.latitude) - 1e-12
            <= point.latitude
            <= max(previous.latitude, current.latitude) + 1e-12
        ):
            return True

        crosses_latitude = (current.latitude > point.latitude) != (
            previous.latitude > point.latitude
        )
        if crosses_latitude:
            crossing_longitude = (
                (previous.longitude - current.longitude)
                * (point.latitude - current.latitude)
                / (previous.latitude - current.latitude)
                + current.longitude
            )
            if point.longitude < crossing_longitude:
                inside = not inside
        previous = current
    return inside


class SecurityEngine:
    """Evaluate loitering, restricted-zone, and configured vehicle rules."""

    def __init__(
        self,
        zones: Iterable[RestrictedZone] | None = None,
        loitering_threshold_seconds: float = 300.0,
        suspicious_vehicle_zone_ids: Iterable[str] = (),
        correlation_window_seconds: float = 60.0,
        severity_by_rule: Mapping[str, Severity | str] | None = None,
        alert_engine: AlertEngine | None = None,
    ) -> None:
        if (
            not isfinite(loitering_threshold_seconds)
            or loitering_threshold_seconds < 0
        ):
            raise ValueError(
                "loitering_threshold_seconds must be finite and non-negative"
            )
        self.zones = tuple(zones or ())
        if any(not isinstance(zone, RestrictedZone) for zone in self.zones):
            raise TypeError("zones must contain RestrictedZone objects")
        zone_ids = [zone.id for zone in self.zones]
        if len(zone_ids) != len(set(zone_ids)):
            raise ValueError("Restricted zone IDs must be unique")

        suspicious_zone_ids = tuple(dict.fromkeys(suspicious_vehicle_zone_ids))
        if any(
            not isinstance(zone_id, str) or not zone_id.strip()
            for zone_id in suspicious_zone_ids
        ):
            raise ValueError("Suspicious vehicle zone IDs must be non-empty strings")
        unknown_zone_ids = set(suspicious_zone_ids) - set(zone_ids)
        if unknown_zone_ids:
            raise ValueError(
                f"Unknown suspicious vehicle zone IDs: {sorted(unknown_zone_ids)!r}"
            )

        self.loitering_threshold = timedelta(seconds=loitering_threshold_seconds)
        self.suspicious_vehicle_zone_ids = frozenset(suspicious_zone_ids)
        self.severity_by_rule = dict(_DEFAULT_SEVERITIES)
        if severity_by_rule is not None:
            for rule_name, severity in severity_by_rule.items():
                if rule_name not in _DEFAULT_SEVERITIES:
                    raise ValueError(f"Unknown security rule: {rule_name!r}")
                try:
                    self.severity_by_rule[rule_name] = (
                        severity
                        if isinstance(severity, Severity)
                        else Severity(str(severity).upper())
                    )
                except ValueError as exc:
                    raise ValueError(
                        f"Invalid severity for rule {rule_name!r}"
                    ) from exc
        self.alert_engine = alert_engine or AlertEngine(
            correlation_window_seconds=correlation_window_seconds
        )
        self._tracks: dict[tuple[ObjectType, str], _TrackState] = {}

    def evaluate(
        self,
        events: Iterable[SecurityEvent] | None,
        ended_track_ids: Iterable[str] = (),
    ) -> list[SecurityAlert]:
        """Evaluate supplied events and return the full alert history.

        Track IDs explicitly listed in ``ended_track_ids`` are ended after this
        batch, but this only clears SecurityEngine state. In a pipeline that
        also uses EventEngine, prefer TrackLifecycleCoordinator.end_track() to
        keep both engines synchronized. A missing observation alone does not
        mean that an object left. Events without track IDs can trigger zone
        rules, but not loitering.
        """
        event_values = self._normalize_events(events)
        ended_ids = tuple(ended_track_ids)
        if any(not isinstance(track_id, str) or not track_id.strip() for track_id in ended_ids):
            raise ValueError("ended_track_ids must contain non-empty strings")

        for event in sorted(event_values, key=lambda value: value.timestamp):
            track_state = self._update_track(event)
            self._evaluate_zones(event, track_state)
            if event.object_type == ObjectType.PERSON and event.track_id is not None:
                self._evaluate_loitering(event, track_state)

        for track_id in dict.fromkeys(track_id.strip() for track_id in ended_ids):
            self.end_track(track_id)
        return list(self.alert_engine.history)

    @staticmethod
    def _normalize_events(
        events: Iterable[SecurityEvent] | None,
    ) -> list[SecurityEvent]:
        if events is None:
            return []
        if isinstance(events, (str, bytes, Mapping)):
            raise TypeError("events must be an iterable of SecurityEvent objects")
        try:
            event_values = list(events)
        except TypeError as exc:
            raise TypeError("events must be an iterable of SecurityEvent objects") from exc
        if any(not isinstance(event, SecurityEvent) for event in event_values):
            raise TypeError("events must contain SecurityEvent objects")
        return event_values

    def _update_track(self, event: SecurityEvent) -> _TrackState | None:
        if event.track_id is None:
            return None
        key = (event.object_type, event.track_id)
        state = self._tracks.get(key)
        if state is None:
            state = _TrackState(
                first_seen=event.timestamp,
                last_seen=event.timestamp,
                lifecycle_id=event.id,
                seen_event_ids={event.id},
            )
            self._tracks[key] = state
            return state
        if event.timestamp < state.first_seen:
            state.first_seen = event.timestamp
        if event.timestamp > state.last_seen:
            state.last_seen = event.timestamp
        state.seen_event_ids.add(event.id)
        return state

    def _evaluate_loitering(
        self,
        event: SecurityEvent,
        state: _TrackState | None,
    ) -> None:
        if state is None or state.last_seen - state.first_seen < self.loitering_threshold:
            return
        active_zone_incidents = tuple(state.zone_incident_keys.values())
        incident_key = (
            active_zone_incidents[0]
            if len(active_zone_incidents) == 1
            else f"person_loitering:{event.track_id}:{state.lifecycle_id}"
        )
        self.alert_engine.create_alert(
            event_ids=sorted(state.seen_event_ids),
            timestamp=state.last_seen,
            severity=self.severity_by_rule["person_loitering"],
            description=f"Person loitering detected (track {event.track_id})",
            location=event.location,
            incident_key=incident_key,
            correlation_key=incident_key,
            rule_id="person_loitering",
        )

    def _evaluate_zones(
        self,
        event: SecurityEvent,
        state: _TrackState | None,
    ) -> None:
        if not isinstance(event.coordinates, Coordinates):
            return

        for zone in self.zones:
            is_inside = (
                event.object_type in zone.object_types
                and _point_in_zone(event.coordinates, zone.boundary)
            )
            was_inside = state is not None and zone.id in state.zone_ids
            if state is not None:
                if is_inside:
                    state.zone_ids.add(zone.id)
                else:
                    state.zone_ids.discard(zone.id)
                    state.zone_incident_keys.pop(zone.id, None)
            if not is_inside:
                continue

            if state is None:
                incident_key = (
                    f"restricted_area_intrusion:{zone.id}:event:{event.id}"
                )
            elif was_inside:
                incident_key = state.zone_incident_keys[zone.id]
            else:
                visit = state.zone_entry_counts.get(zone.id, 0) + 1
                state.zone_entry_counts[zone.id] = visit
                incident_key = (
                    f"restricted_area_intrusion:{zone.id}:"
                    f"{state.lifecycle_id}:visit:{visit}"
                )
                state.zone_incident_keys[zone.id] = incident_key
            self.alert_engine.create_alert(
                event_ids=[event.id],
                timestamp=event.timestamp,
                severity=self.severity_by_rule["restricted_area_intrusion"],
                description=f"{event.object_type.value.capitalize()} entered "
                f"restricted zone {zone.name}",
                location=zone.name,
                incident_key=incident_key,
                correlation_key=incident_key,
                rule_id="restricted_area_intrusion",
            )

            if (
                event.object_type == ObjectType.VEHICLE
                and zone.id in self.suspicious_vehicle_zone_ids
            ):
                self.alert_engine.create_alert(
                    event_ids=[event.id],
                    timestamp=event.timestamp,
                    severity=self.severity_by_rule["suspicious_vehicle"],
                    description=f"Vehicle entered configured suspicious-vehicle "
                    f"zone {zone.name}",
                    location=zone.name,
                    incident_key=incident_key,
                    correlation_key=incident_key,
                    rule_id="suspicious_vehicle",
                )

    def end_track(self, track_id: str) -> None:
        """End security state for a track without deleting alert history.

        For a new lifecycle with the same track ID, also call
        :meth:`EventEngine.end_track` so the next lifecycle gets a new event ID.
        """
        if not isinstance(track_id, str) or not track_id.strip():
            raise ValueError("track_id must be a non-empty string")
        normalized_track_id = track_id.strip()
        for track_key in list(self._tracks):
            if track_key[1] == normalized_track_id:
                del self._tracks[track_key]

    def clear(self) -> None:
        """Reset tracked presence and the owned alert history."""
        self._tracks.clear()
        self.alert_engine.clear()
