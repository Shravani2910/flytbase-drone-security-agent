"""Coordinate track termination across event and security processing."""

from __future__ import annotations

from .event_engine import EventEngine
from .security_engine import SecurityEngine


class TrackLifecycleCoordinator:
    """Provide one idempotent operation for ending a tracked identity."""

    def __init__(
        self,
        event_engine: EventEngine,
        security_engine: SecurityEngine,
    ) -> None:
        self.event_engine = event_engine
        self.security_engine = security_engine

    def end_track(self, track_id: str) -> None:
        """End a track in both engines, propagating any failure.

        Both engine operations are idempotent, so callers may safely retry if
        one engine completes and the other raises.
        """
        if not isinstance(track_id, str) or not track_id.strip():
            raise ValueError("track_id must be a non-empty string")
        normalized_track_id = track_id.strip()
        self.event_engine.end_track(normalized_track_id)
        self.security_engine.end_track(normalized_track_id)
