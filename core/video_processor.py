"""Coordinate video reading, detector inference, tracking, events, and alerts."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from pathlib import Path

from .detection_converter import DetectionConverter
from .detector import DetectionResult, Detector
from .event_engine import EventEngine
from .models import Detection, SecurityAlert, SecurityEvent
from .security_engine import SecurityEngine
from .track_lifecycle import TrackLifecycleCoordinator
from .tracking import IoUTracker, Tracker, TrackerUpdate
from .video_source import OpenCVVideoReader, VideoFramePacket, VideoSourceError


class VideoProcessingError(RuntimeError):
    """A processing failure that retains source, frame, and stage context."""

    def __init__(
        self,
        source_id: str,
        stage: str,
        message: str,
        frame_index: int | None = None,
        frame_id: str | None = None,
        partial_result: VideoProcessingResult | None = None,
        pending_track_ids: tuple[str, ...] = (),
    ) -> None:
        self.source_id = source_id
        self.stage = stage
        self.frame_index = frame_index
        self.frame_id = frame_id
        self.partial_result = partial_result
        self.pending_track_ids = pending_track_ids
        context = f"source_id={source_id!r}, stage={stage!r}"
        if frame_index is not None:
            context += f", frame_index={frame_index}"
        if frame_id is not None:
            context += f", frame_id={frame_id!r}"
        super().__init__(f"{message} ({context})")


@dataclass(frozen=True)
class FrameSamplingConfig:
    """Frame stride and optional minimum media-time processing interval."""

    frame_stride: int = 1
    processing_interval_seconds: float | None = None

    def __post_init__(self) -> None:
        if (
            isinstance(self.frame_stride, bool)
            or not isinstance(self.frame_stride, int)
            or self.frame_stride < 1
        ):
            raise ValueError("frame_stride must be a positive integer")
        interval = self.processing_interval_seconds
        if interval is not None:
            try:
                valid_interval = isfinite(interval) and interval >= 0
            except TypeError as exc:
                raise ValueError(
                    "processing_interval_seconds must be finite and non-negative"
                ) from exc
            if not valid_interval:
                raise ValueError(
                    "processing_interval_seconds must be finite and non-negative"
                )


@dataclass(frozen=True)
class FrameIssue:
    frame_index: int
    frame_id: str
    message: str


@dataclass(frozen=True)
class VideoProcessingResult:
    """Source-scoped run output plus a snapshot of cumulative alert history.

    ``alerts`` contains alerts created or visibly updated during this run.
    ``alert_history`` snapshots the shared SecurityEngine's complete history.
    """

    source_id: str
    timestamp_origin: str
    frames_read: int
    frames_processed: int
    frames_skipped: int
    invalid_frames: tuple[FrameIssue, ...]
    detections: tuple[Detection, ...]
    events: tuple[SecurityEvent, ...]
    alerts: tuple[SecurityAlert, ...]
    alert_history: tuple[SecurityAlert, ...] = ()


TrackerFactory = Callable[[str], Tracker]


class VideoProcessor:
    """Run a supplied detector; no pretrained model or fake detector is bundled.

    A successful ``DetectionResult`` with no observations advances the tracker
    as a genuine missed-observation frame. Invalid frames and skipped frames
    are not passed to the tracker. Detector and processing exceptions stop the
    video with contextual ``VideoProcessingError``; they do not expire tracks.
    Track IDs are deterministic and namespaced by the stable ``source_id`` plus
    a content fingerprint, so replays are stable and different files do not
    collide when a caller reuses the same source ID.
    """

    def __init__(
        self,
        detector: Detector,
        event_engine: EventEngine | None = None,
        security_engine: SecurityEngine | None = None,
        tracker_factory: TrackerFactory = IoUTracker,
        converter: DetectionConverter | None = None,
    ) -> None:
        if not callable(getattr(detector, "detect", None)):
            raise TypeError("detector must provide a callable detect(frame) method")
        self.detector = detector
        self.event_engine = event_engine or EventEngine()
        self.security_engine = security_engine or SecurityEngine()
        self.track_lifecycle = TrackLifecycleCoordinator(
            self.event_engine,
            self.security_engine,
        )
        self.tracker_factory = tracker_factory
        self.converter = converter or DetectionConverter()
        self._pending_track_terminations: dict[str, set[str]] = {}
        self._completed_track_terminations: dict[str, set[str]] = {}

    def process_video(
        self,
        video_path: str | Path,
        source_id: str,
        recording_start_time: datetime | str | None = None,
        sampling: FrameSamplingConfig | None = None,
    ) -> VideoProcessingResult:
        """Process a video sequentially and release capture resources on every exit.

        OpenCV ``read()`` returning false is normal end-of-stream only when
        valid frame-count metadata confirms that all reported frames were
        decoded. Otherwise processing raises with a partial result. A successful
        empty detector result ages tracks; detector exceptions, invalid frames,
        and deliberately skipped frames do not. At verified end-of-stream,
        remaining tracks are ended through the lifecycle coordinator.
        """
        if not isinstance(source_id, str) or not source_id.strip():
            raise ValueError("source_id must be a non-empty stable source identifier")
        normalized_source_id = source_id.strip()
        sample_config = sampling or FrameSamplingConfig()
        frames_read = 0
        frames_processed = 0
        frames_skipped = 0
        invalid_frames: list[FrameIssue] = []
        detections: list[Detection] = []
        events_by_id: dict[str, SecurityEvent] = {}
        last_processed_offset: float | None = None
        initial_alert_states = {
            alert.id: self._alert_signature(alert)
            for alert in self.security_engine.alert_engine.history
        }

        reader = OpenCVVideoReader(
            video_path,
            normalized_source_id,
            recording_start_time=recording_start_time,
        )
        try:
            with reader:
                effective_source_id = reader.effective_source_id
                if effective_source_id is None:
                    raise VideoProcessingError(
                        normalized_source_id,
                        "video_source",
                        "Video source identity was not initialized",
                    )
                try:
                    tracker = self.tracker_factory(effective_source_id)
                except Exception as exc:
                    raise VideoProcessingError(
                        normalized_source_id,
                        "tracker_initialization",
                        "Unable to initialize tracker",
                    ) from exc

                self._coordinate_terminations(
                    normalized_source_id,
                    effective_source_id,
                    tuple(self._pending_track_terminations.get(effective_source_id, ())),
                    tracker=None,
                    packet=None,
                )

                for packet in reader:
                    frames_read += 1
                    if not packet.is_valid or packet.image is None:
                        invalid_frames.append(
                            FrameIssue(
                                frame_index=packet.frame_index,
                                frame_id=packet.metadata.id,
                                message=packet.invalid_reason or "Invalid video frame",
                            )
                        )
                        continue
                    if not self._should_process(
                        packet,
                        sample_config,
                        last_processed_offset,
                    ):
                        frames_skipped += 1
                        continue

                    try:
                        detector_result = self.detector.detect(packet.image)
                        if not isinstance(detector_result, DetectionResult):
                            raise TypeError(
                                "detector.detect must return a DetectionResult"
                            )
                        image_height, image_width = packet.image.shape[:2]
                        for observation in detector_result.observations:
                            observation.bounding_box.validate_for_frame(
                                image_width,
                                image_height,
                            )
                    except Exception as exc:
                        raise self._processing_error(
                            normalized_source_id,
                            "detection",
                            "Detector failed or returned invalid observations",
                            packet,
                            exc,
                        ) from exc

                    try:
                        tracker_update = tracker.update(detector_result.observations)
                        if not isinstance(tracker_update, TrackerUpdate):
                            raise TypeError("tracker.update must return TrackerUpdate")
                    except Exception as exc:
                        raise self._processing_error(
                            normalized_source_id,
                            "tracking",
                            "Tracker failed",
                            packet,
                            exc,
                        ) from exc

                    self._coordinate_terminations(
                        normalized_source_id,
                        effective_source_id,
                        tracker_update.ended_track_ids,
                        tracker=tracker,
                        packet=packet,
                    )

                    try:
                        frame_detections = self.converter.convert(
                            tracker_update.observations,
                            packet.metadata,
                        )
                        engine_events = self.event_engine.process_detections(
                            frame_detections
                        )
                        frame_detection_ids = {
                            detection.id for detection in frame_detections
                        }
                        frame_events = [
                            event
                            for event in engine_events
                            if frame_detection_ids.intersection(event.detection_ids)
                        ]
                        self.security_engine.evaluate(frame_events)
                    except Exception as exc:
                        raise self._processing_error(
                            normalized_source_id,
                            "event_security",
                            "Event or security processing failed",
                            packet,
                            exc,
                        ) from exc

                    detections.extend(frame_detections)
                    for event in frame_events:
                        events_by_id[event.id] = event
                    frames_processed += 1
                    last_processed_offset = packet.media_time_seconds

                try:
                    ended_track_ids = tracker.end_all()
                except Exception as exc:
                    raise VideoProcessingError(
                        normalized_source_id,
                        "tracking_end",
                        "Tracker failed while listing remaining tracks",
                    ) from exc
                self._coordinate_terminations(
                    normalized_source_id,
                    effective_source_id,
                    ended_track_ids,
                    tracker=tracker,
                    packet=None,
                )

                return self._build_result(
                    normalized_source_id,
                    reader.timestamp_origin,
                    frames_read,
                    frames_processed,
                    frames_skipped,
                    invalid_frames,
                    detections,
                    events_by_id,
                    initial_alert_states,
                )
        except VideoSourceError as exc:
            partial_result = self._build_result(
                normalized_source_id,
                reader.timestamp_origin,
                frames_read,
                frames_processed,
                frames_skipped,
                invalid_frames,
                detections,
                events_by_id,
                initial_alert_states,
            )
            raise VideoProcessingError(
                normalized_source_id,
                "video_source",
                str(exc),
                exc.frame_index,
                exc.frame_id,
                partial_result,
            ) from exc
        except VideoProcessingError as exc:
            if exc.partial_result is None:
                exc.partial_result = self._build_result(
                    normalized_source_id,
                    reader.timestamp_origin,
                    frames_read,
                    frames_processed,
                    frames_skipped,
                    invalid_frames,
                    detections,
                    events_by_id,
                    initial_alert_states,
                )
            raise
        except Exception as exc:
            partial_result = self._build_result(
                normalized_source_id,
                reader.timestamp_origin,
                frames_read,
                frames_processed,
                frames_skipped,
                invalid_frames,
                detections,
                events_by_id,
                initial_alert_states,
            )
            raise VideoProcessingError(
                normalized_source_id,
                "video_processing",
                str(exc),
                partial_result=partial_result,
            ) from exc

    @staticmethod
    def _alert_signature(alert: SecurityAlert) -> tuple[object, ...]:
        return (
            tuple(alert.event_ids),
            alert.timestamp,
            alert.severity,
            alert.description,
            alert.location,
            alert.acknowledged,
            alert.acknowledged_at,
        )

    def _build_result(
        self,
        source_id: str,
        timestamp_origin: str,
        frames_read: int,
        frames_processed: int,
        frames_skipped: int,
        invalid_frames: list[FrameIssue],
        detections: list[Detection],
        events_by_id: dict[str, SecurityEvent],
        initial_alert_states: dict[str, tuple[object, ...]],
    ) -> VideoProcessingResult:
        alert_history = self.security_engine.alert_engine.history
        changed_alerts = tuple(
            alert
            for alert in alert_history
            if initial_alert_states.get(alert.id) != self._alert_signature(alert)
        )
        return VideoProcessingResult(
            source_id=source_id,
            timestamp_origin=timestamp_origin,
            frames_read=frames_read,
            frames_processed=frames_processed,
            frames_skipped=frames_skipped,
            invalid_frames=tuple(invalid_frames),
            detections=tuple(deepcopy(detections)),
            events=tuple(deepcopy(tuple(events_by_id.values()))),
            alerts=tuple(deepcopy(changed_alerts)),
            alert_history=tuple(deepcopy(alert_history)),
        )

    def _coordinate_terminations(
        self,
        source_id: str,
        effective_source_id: str,
        track_ids: tuple[str, ...],
        tracker: Tracker | None,
        packet: VideoFramePacket | None,
    ) -> None:
        pending = self._pending_track_terminations.setdefault(
            effective_source_id,
            set(),
        )
        completed = self._completed_track_terminations.setdefault(
            effective_source_id,
            set(),
        )
        failures: list[tuple[str, Exception]] = []
        for track_id in dict.fromkeys(track_ids):
            if track_id in completed:
                try:
                    if tracker is not None:
                        self._confirm_tracker_end(tracker, track_id)
                except Exception as exc:
                    pending.add(track_id)
                    failures.append((track_id, exc))
                else:
                    pending.discard(track_id)
                continue
            try:
                self.track_lifecycle.end_track(track_id)
                if tracker is not None:
                    self._confirm_tracker_end(tracker, track_id)
            except Exception as exc:
                pending.add(track_id)
                failures.append((track_id, exc))
            else:
                pending.discard(track_id)
                completed.add(track_id)

        if not pending:
            self._pending_track_terminations.pop(effective_source_id, None)
        if failures:
            message = "; ".join(
                f"{track_id}: {error}" for track_id, error in failures
            )
            raise VideoProcessingError(
                source_id,
                "track_lifecycle",
                f"Failed to coordinate {len(failures)} track termination(s): {message}",
                packet.frame_index if packet is not None else None,
                packet.metadata.id if packet is not None else None,
                pending_track_ids=tuple(sorted(pending)),
            ) from failures[0][1]

    @staticmethod
    def _confirm_tracker_end(tracker: Tracker, track_id: str) -> None:
        confirmer = getattr(tracker, "confirm_ended", None)
        if callable(confirmer):
            confirmer(track_id)

    @staticmethod
    def _should_process(
        packet: VideoFramePacket,
        config: FrameSamplingConfig,
        last_processed_offset: float | None,
    ) -> bool:
        if packet.frame_index % config.frame_stride != 0:
            return False
        interval = config.processing_interval_seconds
        return (
            interval is None
            or last_processed_offset is None
            or packet.media_time_seconds - last_processed_offset >= interval
        )

    @staticmethod
    def _processing_error(
        source_id: str,
        stage: str,
        message: str,
        packet: VideoFramePacket,
        cause: Exception,
    ) -> VideoProcessingError:
        error = VideoProcessingError(
            source_id,
            stage,
            f"{message}: {cause}",
            packet.frame_index,
            packet.metadata.id,
        )
        return error

    def _end_track(
        self,
        source_id: str,
        track_id: str,
        packet: VideoFramePacket | None,
    ) -> None:
        try:
            self.track_lifecycle.end_track(track_id)
        except Exception as exc:
            raise VideoProcessingError(
                source_id,
                "track_lifecycle",
                f"Unable to end track {track_id!r}: {exc}",
                packet.frame_index if packet is not None else None,
                packet.metadata.id if packet is not None else None,
            ) from exc