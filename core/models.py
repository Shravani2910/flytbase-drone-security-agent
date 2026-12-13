"""Shared data models for the drone security processing pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from hashlib import sha256
from math import isfinite
from typing import Iterable, Mapping
from uuid import uuid4


def parse_timestamp(value: datetime | str) -> datetime:
    """Parse an ISO-8601 timestamp and normalize it to aware UTC.

    Naive datetime values and strings without an offset are interpreted as UTC.
    """
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Timestamp must be a non-empty ISO-8601 string")

    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid ISO-8601 timestamp: {value!r}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _stable_detection_id(
    object_type: ObjectType,
    frame_id: str,
    timestamp: datetime,
    confidence: float,
    coordinates: Coordinates | None,
    location: str | None,
    description: str | None,
    track_id: str | None,
) -> str:
    identity = repr(
        (
            object_type.value,
            frame_id,
            timestamp.isoformat(),
            confidence,
            coordinates,
            location,
            description,
            track_id,
        )
    )
    return f"det-{sha256(identity.encode('utf-8')).hexdigest()}"


def new_id(prefix: str) -> str:
    """Create a prefixed identifier."""
    return f"{prefix}-{uuid4().hex}"


@dataclass(frozen=True)
class Coordinates:
    """A latitude/longitude coordinate pair."""

    latitude: float
    longitude: float

    def __post_init__(self) -> None:
        try:
            latitude = float(self.latitude)
            longitude = float(self.longitude)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Coordinates must contain numeric latitude and longitude") from exc
        if not isfinite(latitude) or not isfinite(longitude):
            raise ValueError("Latitude and longitude must be finite")
        if not -90.0 <= latitude <= 90.0:
            raise ValueError("Latitude must be between -90 and 90 degrees")
        if not -180.0 <= longitude <= 180.0:
            raise ValueError("Longitude must be between -180 and 180 degrees")
        object.__setattr__(self, "latitude", latitude)
        object.__setattr__(self, "longitude", longitude)


class ObjectType(str, Enum):
    """Supported object types in Phase 1."""

    PERSON = "person"
    VEHICLE = "vehicle"


class Severity(str, Enum):
    """Security alert severity levels."""

    INFO = "INFO"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


@dataclass
class VideoFrame:
    """A video frame associated with a capture timestamp."""

    id: str
    timestamp: datetime
    source: str | None = None
    description: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("Video frame ID must be a non-empty string")
        self.timestamp = parse_timestamp(self.timestamp)
        if self.description is not None:
            self.description = str(self.description).strip() or None


@dataclass
class Detection:
    """A detected object in a specific video frame."""

    object_type: ObjectType | str
    frame_id: str
    timestamp: datetime
    confidence: float
    coordinates: Coordinates | Mapping[str, float] | Iterable[float] | None = None
    location: str | None = None
    description: str | None = None
    id: str = ""
    track_id: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.object_type, ObjectType):
            self.object_type = self.object_type
        else:
            try:
                self.object_type = ObjectType(str(self.object_type).lower())
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "object_type must be 'person' or 'vehicle'"
                ) from exc

        if not isinstance(self.frame_id, str) or not self.frame_id.strip():
            raise ValueError("Detection frame_id must be a non-empty string")

        self.timestamp = parse_timestamp(self.timestamp)
        try:
            confidence = float(self.confidence)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Detection confidence must be numeric") from exc
        if not isfinite(confidence) or not 0.0 <= confidence <= 1.0:
            raise ValueError("Detection confidence must be between 0 and 1")
        self.confidence = confidence

        if isinstance(self.coordinates, Mapping):
            try:
                latitude = self.coordinates["latitude"]
                longitude = self.coordinates["longitude"]
            except KeyError as exc:
                raise ValueError(
                    "Coordinates mapping must contain 'latitude' and 'longitude'"
                ) from exc
            self.coordinates = Coordinates(
                latitude=latitude,
                longitude=longitude,
            )
        elif isinstance(self.coordinates, Iterable) and not isinstance(
            self.coordinates, (str, bytes)
        ):
            values = list(self.coordinates)
            if len(values) != 2:
                raise ValueError("Coordinates must contain latitude and longitude")
            self.coordinates = Coordinates(
                latitude=values[0],
                longitude=values[1],
            )
        elif self.coordinates is not None and not isinstance(
            self.coordinates, Coordinates
        ):
            raise ValueError("Coordinates must be a Coordinates object or mapping")

        self.location = str(self.location).strip() if self.location is not None else None
        self.description = (
            str(self.description).strip() if self.description is not None else None
        )
        if self.track_id is not None:
            if not isinstance(self.track_id, str) or not self.track_id.strip():
                raise ValueError("Detection track_id must be a non-empty string")
            self.track_id = self.track_id.strip()
        if not isinstance(self.id, str):
            raise ValueError("Detection id must be a non-empty string")
        if self.id:
            if not self.id.strip():
                raise ValueError("Detection id must be a non-empty string")
            self.id = self.id.strip()
        else:
            self.id = _stable_detection_id(
                self.object_type,
                self.frame_id,
                self.timestamp,
                self.confidence,
                self.coordinates if isinstance(self.coordinates, Coordinates) else None,
                self.location,
                self.description,
                self.track_id,
            )


@dataclass
class TelemetryPoint:
    """Normalized drone telemetry at a point in time."""

    timestamp: datetime
    latitude: float
    longitude: float
    altitude: float
    location: str | None = None
    id: str = field(default_factory=lambda: new_id("tel"))

    def __post_init__(self) -> None:
        self.timestamp = parse_timestamp(self.timestamp)
        try:
            latitude = float(self.latitude)
            longitude = float(self.longitude)
            altitude = float(self.altitude)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                "Telemetry latitude, longitude and altitude must be numeric"
            ) from exc
        if not isfinite(latitude) or not isfinite(longitude):
            raise ValueError("Telemetry latitude and longitude must be finite")
        if not isfinite(altitude):
            raise ValueError("Telemetry altitude must be finite")
        if not -90.0 <= latitude <= 90.0:
            raise ValueError("Latitude must be between -90 and 90 degrees")
        if not -180.0 <= longitude <= 180.0:
            raise ValueError("Longitude must be between -180 and 180 degrees")
        if altitude < 0:
            raise ValueError("Altitude cannot be negative")
        self.latitude = latitude
        self.longitude = longitude
        self.altitude = altitude
        self.location = str(self.location).strip() if self.location is not None else None


@dataclass
class SecurityEvent:
    """An event derived from one or more related detections."""

    object_type: ObjectType | str
    frame_id: str
    timestamp: datetime
    description: str
    confidence: float = 1.0
    location: str | None = None
    coordinates: Coordinates | None = None
    related_frame_ids: list[str] = field(default_factory=list)
    detection_count: int = 1
    id: str = field(default_factory=lambda: new_id("evt"))
    track_id: str | None = None
    detection_ids: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if isinstance(self.object_type, ObjectType):
            pass
        else:
            try:
                self.object_type = ObjectType(str(self.object_type).lower())
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "object_type must be 'person' or 'vehicle'"
                ) from exc
        if not isinstance(self.frame_id, str) or not self.frame_id.strip():
            raise ValueError("Security event frame_id must be a non-empty string")
        self.timestamp = parse_timestamp(self.timestamp)
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError("Security event description must be non-empty")
        self.description = self.description.strip()
        try:
            confidence = float(self.confidence)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Security event confidence must be numeric") from exc
        if not isfinite(confidence) or not 0.0 <= confidence <= 1.0:
            raise ValueError("Security event confidence must be between 0 and 1")
        self.confidence = confidence
        frame_ids = list(dict.fromkeys(self.related_frame_ids))
        if self.frame_id in frame_ids:
            frame_ids.remove(self.frame_id)
        self.related_frame_ids = [self.frame_id, *frame_ids]
        self.detection_ids = list(dict.fromkeys(self.detection_ids))
        if self.track_id is not None:
            if not isinstance(self.track_id, str) or not self.track_id.strip():
                raise ValueError("Security event track_id must be a non-empty string")
            self.track_id = self.track_id.strip()


@dataclass
class SecurityAlert:
    """A security alert generated from one or more security events."""

    event_ids: list[str]
    timestamp: datetime
    severity: Severity | str
    description: str
    location: str | None = None
    id: str = field(default_factory=lambda: new_id("alert"))
    acknowledged: bool = False
    acknowledged_at: datetime | None = None
    rule_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.event_ids, list) or not self.event_ids:
            raise ValueError("Security alert must reference at least one event")
        self.timestamp = parse_timestamp(self.timestamp)
        if isinstance(self.severity, Severity):
            pass
        else:
            try:
                self.severity = Severity(str(self.severity).upper())
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "Severity must be INFO, LOW, MEDIUM, HIGH or CRITICAL"
                ) from exc
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError("Security alert description must be non-empty")
        self.description = self.description.strip()
        if not isinstance(self.acknowledged, bool):
            raise ValueError("Security alert acknowledged must be a boolean")
        if self.rule_id is not None:
            if not isinstance(self.rule_id, str) or not self.rule_id.strip():
                raise ValueError("Security alert rule_id must be a non-empty string")
            self.rule_id = self.rule_id.strip()
        if self.acknowledged_at is not None:
            self.acknowledged_at = parse_timestamp(self.acknowledged_at)
            self.acknowledged = True
