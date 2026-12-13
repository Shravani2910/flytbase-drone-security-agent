"""CPU-only, replaceable IoU tracking for detector observations."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from typing import Protocol, Sequence

from .detector import BoundingBox, Observation


@dataclass(frozen=True)
class TrackedObservation:
    observation: Observation
    track_id: str


@dataclass(frozen=True)
class TrackerUpdate:
    observations: tuple[TrackedObservation, ...]
    ended_track_ids: tuple[str, ...] = ()


class Tracker(Protocol):
    """Contract for trackers; call update only after a successful detector call."""

    def update(self, observations: Sequence[Observation]) -> TrackerUpdate:
        """Associate this successful frame's observations with active tracks."""

    def end_all(self) -> tuple[str, ...]:
        """Return active IDs awaiting coordinated termination without clearing them."""


@dataclass
class _Track:
    track_id: str
    label: str
    bounding_box: BoundingBox
    missed_observations: int = 0
    pending_termination: bool = False


def _intersection_over_union(first: BoundingBox, second: BoundingBox) -> float:
    intersection_width = max(
        0.0,
        min(first.x_max, second.x_max) - max(first.x_min, second.x_min),
    )
    intersection_height = max(
        0.0,
        min(first.y_max, second.y_max) - max(first.y_min, second.y_min),
    )
    intersection = intersection_width * intersection_height
    first_area = (first.x_max - first.x_min) * (first.y_max - first.y_min)
    second_area = (second.x_max - second.x_min) * (second.y_max - second.y_min)
    union = first_area + second_area - intersection
    return intersection / union if union > 0 else 0.0


class IoUTracker:
    """Greedy one-to-one matching by class and descending IoU.

    This lightweight tracker needs no model or GPU. IoU matching can switch
    identities when objects cross, overlap heavily, move quickly, or disappear
    for longer than the configured missed-observation allowance. Use a stronger
    tracker implementation through the ``Tracker`` interface for those cases.
    """

    def __init__(
        self,
        source_id: str,
        iou_threshold: float = 0.3,
        max_missed_observations: int = 2,
    ) -> None:
        if not isinstance(source_id, str) or not source_id.strip():
            raise ValueError("source_id must be a non-empty stable source identifier")
        if (
            not isfinite(iou_threshold)
            or not 0.0 < iou_threshold <= 1.0
        ):
            raise ValueError("iou_threshold must be greater than 0 and at most 1")
        if (
            isinstance(max_missed_observations, bool)
            or not isinstance(max_missed_observations, int)
            or max_missed_observations < 0
        ):
            raise ValueError("max_missed_observations must be a non-negative integer")
        self.source_id = source_id.strip()
        self.iou_threshold = float(iou_threshold)
        self.max_missed_observations = max_missed_observations
        self._source_token = sha256(self.source_id.encode("utf-8")).hexdigest()
        self._next_track_number = 1
        self._tracks: dict[str, _Track] = {}

    def update(self, observations: Sequence[Observation]) -> TrackerUpdate:
        values = tuple(observations)
        if any(not isinstance(value, Observation) for value in values):
            raise TypeError("observations must contain Observation objects")

        candidates: list[tuple[float, str, int]] = []
        for track_id, track in self._tracks.items():
            if track.pending_termination:
                continue
            for observation_index, observation in enumerate(values):
                if track.label.casefold() != observation.label.casefold():
                    continue
                overlap = _intersection_over_union(
                    track.bounding_box,
                    observation.bounding_box,
                )
                if overlap > 0 and overlap >= self.iou_threshold:
                    candidates.append((-overlap, track_id, observation_index))
        candidates.sort()

        matched_tracks: set[str] = set()
        matched_observations: dict[int, str] = {}
        for candidate in candidates:
            track_id = candidate[1]
            observation_index = candidate[2]
            if track_id in matched_tracks or observation_index in matched_observations:
                continue
            matched_tracks.add(track_id)
            matched_observations[observation_index] = track_id

        ended_track_ids: list[str] = []
        for track_id, track in tuple(self._tracks.items()):
            if track.pending_termination:
                ended_track_ids.append(track_id)
                continue
            if track_id in matched_tracks:
                continue
            track.missed_observations += 1
            if track.missed_observations > self.max_missed_observations:
                ended_track_ids.append(track_id)
                track.pending_termination = True

        tracked: list[TrackedObservation] = []
        for observation_index, observation in enumerate(values):
            track_id = matched_observations.get(observation_index)
            if track_id is None:
                track_id = self._new_track_id()
                self._tracks[track_id] = _Track(
                    track_id=track_id,
                    label=observation.label,
                    bounding_box=observation.bounding_box,
                )
            else:
                track = self._tracks[track_id]
                track.bounding_box = observation.bounding_box
                track.missed_observations = 0
            tracked.append(TrackedObservation(observation, track_id))
        return TrackerUpdate(tuple(tracked), tuple(sorted(ended_track_ids)))

    def end_all(self) -> tuple[str, ...]:
        track_ids = tuple(sorted(self._tracks))
        return track_ids

    def confirm_ended(self, track_id: str) -> None:
        if not isinstance(track_id, str) or not track_id.strip():
            raise ValueError("track_id must be a non-empty string")
        self._tracks.pop(track_id.strip(), None)

    def _new_track_id(self) -> str:
        track_id = (
            f"track-{self._source_token}-{self._next_track_number:08d}"
        )
        self._next_track_number += 1
        return track_id
