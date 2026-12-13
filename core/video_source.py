"""OpenCV video-file reading and deterministic frame metadata."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from hashlib import sha256
import os
from math import isfinite
from pathlib import Path
import time
from typing import Iterator

import cv2
import numpy as np

from .models import VideoFrame, parse_timestamp


class TimestampBasis(str, Enum):
    """How a frame's media offset was selected."""

    MEDIA = "media"
    FRAME_RATE = "frame_index_fps_fallback"
    PROCESSING_TIME = "processing_time_fallback"


class VideoSourceError(RuntimeError):
    """An OpenCV source failure with source and optional frame context."""

    def __init__(
        self,
        message: str,
        source_id: str,
        frame_index: int | None = None,
        frame_id: str | None = None,
    ) -> None:
        self.source_id = source_id
        self.frame_index = frame_index
        self.frame_id = frame_id
        context = f"source_id={source_id!r}"
        if frame_index is not None:
            context += f", frame_index={frame_index}"
        if frame_id is not None:
            context += f", frame_id={frame_id!r}"
        super().__init__(f"{message} ({context})")


@dataclass(frozen=True)
class VideoFramePacket:
    """A decoded frame and its model-compatible metadata."""

    image: np.ndarray | None
    metadata: VideoFrame
    frame_index: int
    media_time_seconds: float
    timestamp_basis: TimestampBasis
    invalid_reason: str | None = None

    @property
    def is_valid(self) -> bool:
        return self.image is not None and self.invalid_reason is None


def _frame_id(source_id: str, frame_index: int) -> str:
    source_token = sha256(source_id.encode("utf-8")).hexdigest()
    return f"frame-{source_token}-{frame_index:012d}"


def _file_fingerprint(video_path: Path) -> str:
    digest = sha256()
    try:
        with video_path.open("rb") as source_file:
            while True:
                chunk = source_file.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
    except FileNotFoundError:
        # OpenCV remains responsible for reporting a missing source. This path
        # fallback also keeps mocked VideoCapture tests and readers deterministic.
        fallback = os.path.normcase(os.path.abspath(video_path))
        digest.update(fallback.encode("utf-8"))
    return digest.hexdigest()


class OpenCVVideoReader:
    """Read frames sequentially from a video file using OpenCV.

    Source IDs must be stable. Frame IDs are deterministic for the same source
    ID, file contents, and decoded frame index. Content fingerprinting makes
    different files distinct even if a caller accidentally reuses a source ID.

    OpenCV media timestamps are preferred. If unavailable, frame index/FPS is
    used when FPS is valid. With no valid media timestamp or FPS, elapsed
    processing time is used. Unless ``recording_start_time`` is supplied, all
    timestamps are anchored to the UTC time this reader starts; that origin is
    processing time and must not be interpreted as the video's recording time.
    """

    def __init__(
        self,
        video_path: str | os.PathLike[str],
        source_id: str,
        recording_start_time: datetime | str | None = None,
    ) -> None:
        if not isinstance(source_id, str) or not source_id.strip():
            raise ValueError("source_id must be a non-empty stable source identifier")
        self.video_path = Path(video_path)
        self.source_id = source_id.strip()
        self._recording_start_time = (
            parse_timestamp(recording_start_time)
            if recording_start_time is not None
            else None
        )
        self.source_fingerprint: str | None = None
        self.effective_source_id: str | None = None
        self._capture: cv2.VideoCapture | None = None
        self._fps: float | None = None
        self._frame_count: int | None = None
        self._timestamp_origin: datetime | None = None
        self._monotonic_origin: float | None = None
        self._frame_index = 0
        self._last_media_offset: float | None = None

    @property
    def timestamp_origin(self) -> str:
        return "recording_start_time" if self._recording_start_time else "processing_time_utc"

    def __enter__(self) -> OpenCVVideoReader:
        try:
            self.source_fingerprint = _file_fingerprint(self.video_path)
            self.effective_source_id = sha256(
                f"{self.source_id}\0{self.source_fingerprint}".encode("utf-8")
            ).hexdigest()
            capture = cv2.VideoCapture(str(self.video_path))
            self._capture = capture
            if not capture.isOpened():
                raise VideoSourceError(
                    f"Unable to open video file {str(self.video_path)!r}",
                    self.source_id,
                )
            try:
                fps_value = float(capture.get(cv2.CAP_PROP_FPS))
            except (AttributeError, TypeError, ValueError, OverflowError, cv2.error):
                fps_value = float("nan")
            self._fps = fps_value if isfinite(fps_value) and fps_value > 0 else None
            try:
                frame_count = float(capture.get(cv2.CAP_PROP_FRAME_COUNT))
            except (AttributeError, TypeError, ValueError, OverflowError, cv2.error):
                frame_count = float("nan")
            if (
                isfinite(frame_count)
                and frame_count > 0
                and frame_count.is_integer()
            ):
                self._frame_count = int(frame_count)
            self._timestamp_origin = (
                self._recording_start_time or datetime.now(timezone.utc)
            )
            self._monotonic_origin = time.monotonic()
            return self
        except Exception as exc:
            self._release()
            if isinstance(exc, VideoSourceError):
                raise
            raise VideoSourceError(
                f"Unable to initialize video file {str(self.video_path)!r}",
                self.source_id,
            ) from exc

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        _ = (exc_type, exc, traceback)
        self._release()

    def _release(self) -> None:
        capture = self._capture
        self._capture = None
        if capture is not None:
            capture.release()

    def __iter__(self) -> Iterator[VideoFramePacket]:
        if self._capture is None:
            raise RuntimeError("OpenCVVideoReader must be entered before iteration")
        while True:
            frame_index = self._frame_index
            try:
                success, image = self._capture.read()
            except Exception as exc:
                frame_id = self._current_frame_id(frame_index)
                raise VideoSourceError(
                    "OpenCV failed while decoding a frame",
                    self.source_id,
                    frame_index,
                    frame_id,
                ) from exc
            if not success:
                frame_id = self._current_frame_id(frame_index)
                if self._frame_count is None:
                    raise VideoSourceError(
                        "OpenCV stopped but EOF cannot be verified because frame "
                        "count metadata is unavailable or invalid",
                        self.source_id,
                        frame_index,
                        frame_id,
                    )
                if frame_index < self._frame_count:
                    raise VideoSourceError(
                        f"Video stopped before its reported frame count "
                        f"({self._frame_count})",
                        self.source_id,
                        frame_index,
                        frame_id,
                    )
                return

            self._frame_index += 1
            media_offset, basis = self._get_media_offset(frame_index)
            origin = self._timestamp_origin
            if origin is None:
                raise RuntimeError("Video reader timestamp origin is not initialized")
            timestamp = origin + timedelta(seconds=media_offset)
            effective_source_id = self.effective_source_id
            if effective_source_id is None:
                raise RuntimeError("Video source identity is not initialized")
            valid_image = (
                isinstance(image, np.ndarray)
                and image.size > 0
                and image.ndim in (2, 3)
                and all(dimension > 0 for dimension in image.shape)
            )
            reason = None if valid_image else "OpenCV returned an invalid frame"
            yield VideoFramePacket(
                image=image if valid_image else None,
                metadata=VideoFrame(
                    id=_frame_id(effective_source_id, frame_index),
                    timestamp=timestamp,
                    source=str(self.video_path),
                ),
                frame_index=frame_index,
                media_time_seconds=media_offset,
                timestamp_basis=basis,
                invalid_reason=reason,
            )

    def _current_frame_id(self, frame_index: int) -> str | None:
        if self.effective_source_id is None:
            return None
        return _frame_id(self.effective_source_id, frame_index)

    def _get_media_offset(self, frame_index: int) -> tuple[float, TimestampBasis]:
        if self._capture is None:
            raise RuntimeError("Video reader is not open")
        try:
            media_value = float(self._capture.get(cv2.CAP_PROP_POS_MSEC)) / 1000.0
        except (AttributeError, TypeError, ValueError, OverflowError, cv2.error):
            media_value = float("nan")

        if (
            isfinite(media_value)
            and media_value >= 0
            and (
                self._last_media_offset is None
                or media_value > self._last_media_offset
            )
        ):
            self._last_media_offset = media_value
            return media_value, TimestampBasis.MEDIA

        if self._fps is not None:
            fallback_offset = frame_index / self._fps
            if self._last_media_offset is not None:
                fallback_offset = max(
                    fallback_offset,
                    self._last_media_offset + 1.0 / self._fps,
                )
            self._last_media_offset = fallback_offset
            return fallback_offset, TimestampBasis.FRAME_RATE

        monotonic_origin = self._monotonic_origin
        if monotonic_origin is None:
            raise RuntimeError("Video reader processing-time origin is not initialized")
        fallback_offset = max(0.0, time.monotonic() - monotonic_origin)
        if self._last_media_offset is not None:
            fallback_offset = max(fallback_offset, self._last_media_offset + 1e-6)
        self._last_media_offset = fallback_offset
        return fallback_offset, TimestampBasis.PROCESSING_TIME
