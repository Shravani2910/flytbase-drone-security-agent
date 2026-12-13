"""Telemetry normalization and frame association."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import timedelta
from math import isfinite
from typing import Any

from .models import TelemetryPoint, VideoFrame, parse_timestamp


def _get_value(record: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in record:
            return record[key]
    raise ValueError(f"Missing required telemetry field: {keys[0]}")


def normalize_telemetry_record(record: Mapping[str, Any] | TelemetryPoint) -> TelemetryPoint:
    """Validate and normalize one telemetry record or existing telemetry point."""
    if isinstance(record, TelemetryPoint):
        return record
    if not isinstance(record, Mapping):
        raise TypeError("Telemetry record must be a mapping")

    try:
        timestamp = _get_value(record, "timestamp", "time", "Time")
        latitude = _get_value(record, "latitude", "lat")
        longitude = _get_value(record, "longitude", "lon", "lng")
        altitude = _get_value(record, "altitude", "Altitude")
    except ValueError:
        raise

    location = record.get("location", record.get("Location"))
    return TelemetryPoint(
        timestamp=parse_timestamp(timestamp),
        latitude=latitude,
        longitude=longitude,
        altitude=altitude,
        location=location,
    )


def normalize_telemetry(
    records: Iterable[Mapping[str, Any] | TelemetryPoint] | None,
) -> list[TelemetryPoint]:
    """Normalize telemetry records and reject invalid values explicitly."""
    if records is None:
        return []
    if isinstance(records, (str, bytes, Mapping)):
        raise TypeError("Telemetry records must be an iterable of mappings")
    try:
        values = list(records)
    except TypeError as exc:
        raise TypeError("Telemetry records must be an iterable") from exc
    return [normalize_telemetry_record(record) for record in values]


def associate_telemetry_with_frames(
    telemetry: Iterable[Mapping[str, Any] | TelemetryPoint] | None,
    frames: Iterable[Mapping[str, Any] | VideoFrame] | None,
    max_difference_seconds: float = 5.0,
) -> dict[str, TelemetryPoint]:
    """Associate frames with nearest telemetry within the configured time window.

    Duplicate frame IDs are rejected because the result is keyed by frame ID.
    Equidistant telemetry points resolve to the first point in input order.
    """
    if not isfinite(max_difference_seconds) or max_difference_seconds < 0:
        raise ValueError("max_difference_seconds must be finite and non-negative")

    normalized_telemetry = normalize_telemetry(telemetry)
    if frames is None:
        return {}
    if isinstance(frames, (str, bytes, Mapping)):
        raise TypeError("frames must be an iterable")

    try:
        frame_values = list(frames)
    except TypeError as exc:
        raise TypeError("frames must be an iterable") from exc

    maximum_difference = timedelta(seconds=max_difference_seconds)
    associations: dict[str, TelemetryPoint] = {}
    seen_frame_ids: set[str] = set()

    for frame in frame_values:
        if isinstance(frame, VideoFrame):
            normalized_frame = frame
        elif isinstance(frame, Mapping):
            frame_id = _get_value(frame, "id", "frame_id")
            timestamp = _get_value(frame, "timestamp", "time", "Time")
            normalized_frame = VideoFrame(
                id=str(frame_id),
                timestamp=parse_timestamp(timestamp),
                source=frame.get("source"),
                description=frame.get("description"),
            )
        else:
            raise TypeError("frames must contain VideoFrame objects or mappings")

        if normalized_frame.id in seen_frame_ids:
            raise ValueError(f"Duplicate frame ID: {normalized_frame.id!r}")
        seen_frame_ids.add(normalized_frame.id)

        candidates = [
            point
            for point in normalized_telemetry
            if abs(point.timestamp - normalized_frame.timestamp) <= maximum_difference
        ]
        if candidates:
            associations[normalized_frame.id] = min(
                candidates,
                key=lambda point: abs(point.timestamp - normalized_frame.timestamp),
            )

    return associations


class TelemetryProcessor:
    """Reusable telemetry normalization and association processor."""

    def normalize(
        self,
        records: Iterable[Mapping[str, Any] | TelemetryPoint] | None,
    ) -> list[TelemetryPoint]:
        return normalize_telemetry(records)

    def associate(
        self,
        telemetry: Iterable[Mapping[str, Any] | TelemetryPoint] | None,
        frames: Iterable[Mapping[str, Any] | VideoFrame] | None,
        max_difference_seconds: float = 5.0,
    ) -> dict[str, TelemetryPoint]:
        return associate_telemetry_with_frames(
            telemetry,
            frames,
            max_difference_seconds,
        )