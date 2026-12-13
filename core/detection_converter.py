"""Convert supported tracked observations into the existing Detection model."""

from __future__ import annotations

from hashlib import sha256
from typing import Mapping

from .detector import Observation
from .models import Detection, ObjectType, VideoFrame
from .tracking import TrackedObservation


class DetectionConverter:
    """Map detector labels to security types without inventing image coordinates."""

    def __init__(
        self,
        class_map: Mapping[str, ObjectType | str] | None = None,
    ) -> None:
        source_map = (
            class_map
            if class_map is not None
            else {
                "person": ObjectType.PERSON,
                "vehicle": ObjectType.VEHICLE,
            }
        )
        normalized: dict[str, ObjectType] = {}
        for label, object_type in source_map.items():
            if not isinstance(label, str) or not label.strip():
                raise ValueError("Detector class-map labels must be non-empty strings")
            try:
                normalized[label.strip().casefold()] = (
                    object_type
                    if isinstance(object_type, ObjectType)
                    else ObjectType(str(object_type).lower())
                )
            except ValueError as exc:
                raise ValueError(
                    "Detector class map values must be 'person' or 'vehicle'"
                ) from exc
        self.class_map = normalized

    def convert(
        self,
        tracked_observations: tuple[TrackedObservation, ...],
        frame: VideoFrame,
    ) -> list[Detection]:
        detections: list[Detection] = []
        for observation_index, tracked in enumerate(tracked_observations):
            if not isinstance(tracked, TrackedObservation):
                raise TypeError(
                    "tracked_observations must contain TrackedObservation objects"
                )
            observation: Observation = tracked.observation
            object_type = self.class_map.get(observation.label.casefold())
            if object_type is None:
                continue
            box = observation.bounding_box
            identity = repr((
                frame.id,
                observation_index,
                observation.label.casefold(),
                observation.confidence,
                box.x_min,
                box.y_min,
                box.x_max,
                box.y_max,
                tracked.track_id,
            ))
            detection_id = f"det-{sha256(identity.encode('utf-8')).hexdigest()}"
            detections.append(
                Detection(
                    id=detection_id,
                    object_type=object_type,
                    frame_id=frame.id,
                    timestamp=frame.timestamp,
                    confidence=observation.confidence,
                    track_id=tracked.track_id,
                )
            )
        return detections
