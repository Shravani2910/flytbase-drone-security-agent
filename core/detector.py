"""Replaceable object-detector interface and pixel-coordinate observations."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class BoundingBox:
    """Pixel-edge coordinates (x_min, y_min, x_max, y_max).

    Coordinates are non-negative. When frame dimensions are available, call
    ``validate_for_frame``; right/bottom edges equal to the image width/height
    are valid.
    """

    x_min: float
    y_min: float
    x_max: float
    y_max: float

    def __post_init__(self) -> None:
        try:
            values = tuple(float(value) for value in (
                self.x_min,
                self.y_min,
                self.x_max,
                self.y_max,
            ))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Bounding-box coordinates must be numeric") from exc
        if not all(isfinite(value) for value in values):
            raise ValueError("Bounding-box coordinates must be finite")
        if values[0] < 0 or values[1] < 0:
            raise ValueError("Bounding-box coordinates cannot be negative")
        if values[2] <= values[0] or values[3] <= values[1]:
            raise ValueError("Bounding box must have positive area")
        for name, value in zip(
            ("x_min", "y_min", "x_max", "y_max"),
            values,
        ):
            object.__setattr__(self, name, value)

    def validate_for_frame(self, image_width: int, image_height: int) -> None:
        """Reject boxes extending outside the supplied image dimensions."""
        if (
            isinstance(image_width, bool)
            or isinstance(image_height, bool)
            or not isinstance(image_width, int)
            or not isinstance(image_height, int)
            or image_width <= 0
            or image_height <= 0
        ):
            raise ValueError("Image dimensions must be positive integers")
        if self.x_max > image_width or self.y_max > image_height:
            raise ValueError("Bounding box extends beyond the image dimensions")


@dataclass(frozen=True)
class Observation:
    """One detector observation; labels need not be supported by security models."""

    label: str
    confidence: float
    bounding_box: BoundingBox

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise ValueError("Observation label must be a non-empty string")
        object.__setattr__(self, "label", self.label.strip())
        try:
            confidence = float(self.confidence)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Observation confidence must be numeric") from exc
        if not isfinite(confidence) or not 0.0 <= confidence <= 1.0:
            raise ValueError("Observation confidence must be between 0 and 1")
        object.__setattr__(self, "confidence", confidence)
        if not isinstance(self.bounding_box, BoundingBox):
            raise TypeError("Observation bounding_box must be a BoundingBox")


@dataclass(frozen=True)
class DetectionResult:
    """A successful detector call, including a valid result with zero observations.

    Detector failures are represented by exceptions, never by an empty result.
    """

    observations: tuple[Observation, ...] = ()

    def __post_init__(self) -> None:
        try:
            observations = tuple(self.observations)
        except TypeError as exc:
            raise TypeError("Detection observations must be iterable") from exc
        if any(not isinstance(value, Observation) for value in observations):
            raise TypeError("Detection observations must contain Observation objects")
        object.__setattr__(self, "observations", observations)


class Detector(Protocol):
    """Inference adapter contract; implementations may use CPU or optional hardware."""

    def detect(self, frame: np.ndarray) -> DetectionResult:
        """Return observed objects, or raise an exception if inference failed."""
