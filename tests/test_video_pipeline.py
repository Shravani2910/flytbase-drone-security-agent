"""Tests for video reading, detector semantics, tracking, and pipeline integration."""

from datetime import datetime, timedelta, timezone

import cv2
import numpy as np
import pytest

from core.detector import BoundingBox, DetectionResult, Observation
from core.detection_converter import DetectionConverter
from core.event_engine import EventEngine
from core.models import VideoFrame
from core.security_engine import SecurityEngine
from core.tracking import IoUTracker, TrackerUpdate
from core.video_processor import (
    FrameSamplingConfig,
    VideoProcessingError,
    VideoProcessor,
)
from core.video_source import (
    OpenCVVideoReader,
    TimestampBasis,
    VideoSourceError,
)


START_TIME = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
IMAGE = np.zeros((8, 8, 3), dtype=np.uint8)
AUTO_FRAME_COUNT = object()


class MockCapture:
    def __init__(
        self,
        frames: list[object],
        fps: object = 30.0,
        media_positions: list[float] | None = None,
        opened: bool = True,
        frame_count: object = AUTO_FRAME_COUNT,
    ) -> None:
        self.frames = frames
        self.fps = fps
        self.media_positions = media_positions or []
        self.opened = opened
        self.frame_count = (
            len(frames) if frame_count is AUTO_FRAME_COUNT else frame_count
        )
        self.index = 0
        self.released = False

    def isOpened(self) -> bool:
        return self.opened

    def get(self, property_id: int) -> object:
        if property_id == cv2.CAP_PROP_FPS:
            return self.fps
        if property_id == cv2.CAP_PROP_POS_MSEC:
            position_index = max(0, self.index - 1)
            if position_index >= len(self.media_positions):
                return float("nan")
            return self.media_positions[position_index]
        if property_id == cv2.CAP_PROP_FRAME_COUNT:
            return self.frame_count
        raise AssertionError(f"Unexpected OpenCV property: {property_id}")

    def read(self) -> tuple[bool, object | None]:
        if self.index >= len(self.frames):
            return False, None
        frame = self.frames[self.index]
        self.index += 1
        return True, frame

    def release(self) -> None:
        self.released = True


def install_capture(
    monkeypatch: pytest.MonkeyPatch,
    capture: MockCapture,
) -> None:
    monkeypatch.setattr(cv2, "VideoCapture", lambda _path: capture)


class SequenceDetector:
    def __init__(self, results: list[DetectionResult | Exception]) -> None:
        self.results = list(results)
        self.calls = 0

    def detect(self, _frame: np.ndarray) -> DetectionResult:
        result = self.results[self.calls]
        self.calls += 1
        if isinstance(result, Exception):
            raise result
        return result


class RecordingTracker:
    def __init__(self) -> None:
        self.updates: list[tuple[Observation, ...]] = []
        self.ended = False

    def update(self, observations: tuple[Observation, ...]) -> TrackerUpdate:
        self.updates.append(tuple(observations))
        return TrackerUpdate(())

    def end_all(self) -> tuple[str, ...]:
        self.ended = True
        return ()

    def confirm_ended(self, _track_id: str) -> None:
        pass


def person(
    box: tuple[float, float, float, float] = (0, 0, 4, 4),
    confidence: float = 0.9,
) -> Observation:
    return Observation(
        "person",
        confidence,
        BoundingBox(*box),
    )


def test_video_frame_ids_and_media_timestamps_are_stable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture(
        [IMAGE, IMAGE],
        fps=25,
        media_positions=[0, 40],
    )
    install_capture(monkeypatch, capture)

    with OpenCVVideoReader("sample.mp4", "stable-video-1", START_TIME) as reader:
        first_read = list(reader)
    first_ids = [packet.metadata.id for packet in first_read]
    assert first_read[0].timestamp_basis == TimestampBasis.MEDIA
    assert first_read[0].metadata.timestamp == START_TIME
    assert first_read[1].metadata.timestamp == START_TIME + timedelta(
        milliseconds=40
    )
    assert capture.released

    replay_capture = MockCapture(
        [IMAGE, IMAGE],
        fps=25,
        media_positions=[0, 40],
    )
    install_capture(monkeypatch, replay_capture)
    with OpenCVVideoReader("sample.mp4", "stable-video-1", START_TIME) as reader:
        replay_ids = [packet.metadata.id for packet in reader]
    assert replay_ids == first_ids


def test_frame_index_fps_is_used_when_media_timestamps_are_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture(
        [IMAGE, IMAGE],
        fps=2,
        media_positions=[-1, float("nan")],
    )
    install_capture(monkeypatch, capture)

    with OpenCVVideoReader("sample.mp4", "fps-source", START_TIME) as reader:
        packets = list(reader)

    assert [packet.timestamp_basis for packet in packets] == [
        TimestampBasis.FRAME_RATE,
        TimestampBasis.FRAME_RATE,
    ]
    assert [packet.media_time_seconds for packet in packets] == [0, 0.5]
    assert packets[1].metadata.timestamp == START_TIME + timedelta(seconds=0.5)


def test_midstream_read_failure_is_not_reported_as_eof_and_keeps_partial_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture(
        [IMAGE, IMAGE],
        media_positions=[0, 1000],
        frame_count=3,
    )
    install_capture(monkeypatch, capture)
    event_engine = EventEngine()
    processor = VideoProcessor(
        SequenceDetector([
            DetectionResult((person(),)),
            DetectionResult((person(),)),
        ]),
        event_engine=event_engine,
    )

    with pytest.raises(VideoProcessingError) as error:
        processor.process_video(
            "truncated.mp4",
            "truncated-source",
            recording_start_time=START_TIME,
        )

    assert error.value.stage == "video_source"
    assert error.value.frame_index == 2
    assert error.value.frame_id is not None
    assert error.value.partial_result is not None
    assert error.value.partial_result.frames_processed == 2
    assert len(error.value.partial_result.detections) == 2
    assert event_engine._events_by_track_id
    assert capture.released


def test_unavailable_frame_count_returns_explicit_incomplete_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture(
        [IMAGE],
        media_positions=[0],
        frame_count=float("nan"),
    )
    install_capture(monkeypatch, capture)

    with pytest.raises(VideoProcessingError, match="EOF cannot be verified") as error:
        VideoProcessor(SequenceDetector([DetectionResult()])).process_video(
            "unknown-eof.mp4",
            "unknown-eof-source",
            recording_start_time=START_TIME,
        )

    assert error.value.partial_result is not None
    assert error.value.partial_result.frames_processed == 1
    assert capture.released


def test_invalid_fps_uses_processing_time_without_claiming_recording_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture(
        [IMAGE, IMAGE],
        fps=None,
        media_positions=[float("nan"), float("nan")],
    )
    install_capture(monkeypatch, capture)
    monotonic_values = iter([100.0, 100.5, 101.0])
    monkeypatch.setattr(
        "core.video_source.time.monotonic",
        lambda: next(monotonic_values),
    )

    with OpenCVVideoReader("sample.mp4", "processing-source") as reader:
        packets = list(reader)
        timestamp_origin = reader.timestamp_origin

    assert timestamp_origin == "processing_time_utc"
    assert all(
        packet.timestamp_basis == TimestampBasis.PROCESSING_TIME
        for packet in packets
    )
    assert packets[1].metadata.timestamp - packets[0].metadata.timestamp == timedelta(
        seconds=0.5
    )


@pytest.mark.parametrize("fps", [None, 0, -1, float("nan"), float("inf")])
def test_invalid_fps_does_not_break_valid_media_timestamps(
    monkeypatch: pytest.MonkeyPatch,
    fps: object,
) -> None:
    capture = MockCapture([IMAGE], fps=fps, media_positions=[250])
    install_capture(monkeypatch, capture)

    with OpenCVVideoReader("sample.mp4", "media-source", START_TIME) as reader:
        packet = next(iter(reader))

    assert packet.timestamp_basis == TimestampBasis.MEDIA
    assert packet.metadata.timestamp == START_TIME + timedelta(milliseconds=250)


def test_invalid_frame_is_reported_but_does_not_age_tracks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture([IMAGE, None, IMAGE], media_positions=[0, 33, 66])
    install_capture(monkeypatch, capture)
    detector = SequenceDetector([
        DetectionResult((person(),)),
        DetectionResult((person(),)),
    ])
    processor = VideoProcessor(
        detector,
        tracker_factory=lambda source_id: IoUTracker(
            source_id,
            max_missed_observations=0,
        ),
    )

    result = processor.process_video(
        "invalid-frame.mp4",
        "invalid-frame-source",
        recording_start_time=START_TIME,
    )

    assert result.frames_read == 3
    assert result.frames_processed == 2
    assert [issue.frame_index for issue in result.invalid_frames] == [1]
    assert len(result.detections) == 2
    assert result.detections[0].track_id == result.detections[1].track_id
    assert capture.released


def test_successful_empty_result_ages_tracks_and_track_ids_are_not_reused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture(
        [IMAGE, IMAGE, IMAGE],
        media_positions=[0, 1000, 2000],
    )
    install_capture(monkeypatch, capture)
    detector = SequenceDetector([
        DetectionResult((person(),)),
        DetectionResult(),
        DetectionResult((person(),)),
    ])
    event_engine = EventEngine()
    security_engine = SecurityEngine(loitering_threshold_seconds=0)
    processor = VideoProcessor(
        detector,
        event_engine,
        security_engine,
        tracker_factory=lambda source_id: IoUTracker(
            source_id,
            max_missed_observations=0,
        ),
    )

    result = processor.process_video(
        "empty-result.mp4",
        "empty-result-source",
        recording_start_time=START_TIME,
    )

    assert [detection.track_id for detection in result.detections][0] != (
        result.detections[1].track_id
    )
    assert len(event_engine.events) == 2
    assert len(result.alerts) == 2
    assert not event_engine._events_by_track_id
    assert not security_engine._tracks


def test_successful_empty_detection_advances_tracker_but_failure_does_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_capture = MockCapture([IMAGE])
    install_capture(monkeypatch, empty_capture)
    recording_tracker = RecordingTracker()
    empty_processor = VideoProcessor(
        SequenceDetector([DetectionResult()]),
        tracker_factory=lambda _source_id: recording_tracker,
    )
    empty_result = empty_processor.process_video(
        "empty.mp4",
        "empty-detector-source",
        recording_start_time=START_TIME,
    )
    assert empty_result.frames_processed == 1
    assert recording_tracker.updates == [()]
    assert recording_tracker.ended

    failed_capture = MockCapture([IMAGE])
    install_capture(monkeypatch, failed_capture)
    failed_tracker = RecordingTracker()
    failed_processor = VideoProcessor(
        SequenceDetector([RuntimeError("inference unavailable")]),
        tracker_factory=lambda _source_id: failed_tracker,
    )

    with pytest.raises(VideoProcessingError) as error:
        failed_processor.process_video(
            "failure.mp4",
            "failed-detector-source",
            recording_start_time=START_TIME,
        )

    assert error.value.stage == "detection"
    assert error.value.frame_index == 0
    assert error.value.frame_id is not None
    assert failed_tracker.updates == []
    assert not failed_tracker.ended
    assert failed_capture.released


def test_skipped_frames_do_not_advance_the_tracker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture(
        [IMAGE, IMAGE, IMAGE],
        media_positions=[0, 100, 200],
    )
    install_capture(monkeypatch, capture)
    detector = SequenceDetector([
        DetectionResult((person(),)),
        DetectionResult((person(),)),
    ])
    result = VideoProcessor(detector).process_video(
        "sampled.mp4",
        "sampled-source",
        recording_start_time=START_TIME,
        sampling=FrameSamplingConfig(frame_stride=2),
    )

    assert result.frames_skipped == 1
    assert result.frames_processed == 2
    assert result.detections[0].track_id == result.detections[1].track_id


def test_processing_interval_skips_frames_using_media_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture(
        [IMAGE, IMAGE, IMAGE],
        media_positions=[0, 250, 1000],
    )
    install_capture(monkeypatch, capture)
    detector = SequenceDetector([
        DetectionResult(),
        DetectionResult(),
    ])
    result = VideoProcessor(detector).process_video(
        "interval.mp4",
        "interval-source",
        recording_start_time=START_TIME,
        sampling=FrameSamplingConfig(processing_interval_seconds=0.5),
    )

    assert result.frames_processed == 2
    assert result.frames_skipped == 1
    assert detector.calls == 2


def test_iou_tracker_assigns_overlapping_objects_one_to_one() -> None:
    tracker = IoUTracker("overlap-source", iou_threshold=0.3)
    first = tracker.update([
        person((0, 0, 10, 10)),
        person((1, 0, 11, 10)),
    ])
    second = tracker.update([
        person((0, 0, 10, 10)),
        person((2, 0, 12, 10)),
    ])

    first_ids = [value.track_id for value in first.observations]
    second_ids = [value.track_id for value in second.observations]
    assert len(set(first_ids)) == 2
    assert second_ids == first_ids


def test_iou_tracker_rejects_zero_threshold_and_does_not_match_disjoint_boxes() -> None:
    with pytest.raises(ValueError, match="greater than 0"):
        IoUTracker("zero-threshold-source", iou_threshold=0)

    tracker = IoUTracker("disjoint-source", iou_threshold=0.01)
    first = tracker.update([person((0, 0, 1, 1))]).observations[0].track_id
    second = tracker.update([person((6, 6, 7, 7))]).observations[0].track_id
    assert second != first


def test_bounding_boxes_validate_pixel_edges_and_frame_bounds() -> None:
    BoundingBox(0, 0, 8, 8).validate_for_frame(8, 8)

    with pytest.raises(ValueError, match="cannot be negative"):
        BoundingBox(-1, 0, 2, 2)

    with pytest.raises(ValueError, match="extends beyond"):
        BoundingBox(7, 7, 9, 8).validate_for_frame(8, 8)


def test_pipeline_rejects_out_of_frame_detector_box_before_tracking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture([IMAGE], media_positions=[0])
    install_capture(monkeypatch, capture)
    tracker = RecordingTracker()
    processor = VideoProcessor(
        SequenceDetector([
            DetectionResult((
                Observation("person", 0.9, BoundingBox(0, 0, 9, 3)),
            ))
        ]),
        tracker_factory=lambda _source_id: tracker,
    )

    with pytest.raises(VideoProcessingError, match="image dimensions") as error:
        processor.process_video(
            "out-of-frame.mp4",
            "out-of-frame-source",
            recording_start_time=START_TIME,
        )

    assert error.value.stage == "detection"
    assert tracker.updates == []
    assert capture.released


def test_tracker_matches_by_class_and_tracks_unsupported_labels() -> None:
    tracker = IoUTracker("all-classes")
    first = tracker.update([
        Observation("dog", 0.8, BoundingBox(0, 0, 5, 5)),
    ])
    second = tracker.update([
        Observation("dog", 0.7, BoundingBox(1, 1, 6, 6)),
    ])
    assert second.observations[0].track_id == first.observations[0].track_id
    assert DetectionConverter().convert(second.observations, _frame()) == []

    changed_class = tracker.update([
        Observation("person", 0.9, BoundingBox(1, 1, 6, 6)),
    ])
    assert changed_class.observations[0].track_id != first.observations[0].track_id


def _frame():
    return VideoFrame("converter-frame", START_TIME)


def test_source_ids_namespace_tracks_and_detection_ids_survive_replay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_ids: list[tuple[str, str, str]] = []
    for source_id, origin in (
        ("source-alpha", START_TIME),
        ("source-beta", START_TIME),
        ("source-alpha", START_TIME + timedelta(days=1)),
    ):
        capture = MockCapture([IMAGE], media_positions=[0])
        install_capture(monkeypatch, capture)
        result = VideoProcessor(
            SequenceDetector([DetectionResult((person(),))])
        ).process_video(
            "same-path.mp4",
            source_id,
            recording_start_time=origin,
        )
        detection = result.detections[0]
        output_ids.append((detection.frame_id, detection.track_id, detection.id))

    assert output_ids[0] != output_ids[1]
    assert output_ids[0] == output_ids[2]


def test_same_source_id_on_different_files_uses_distinct_namespaces(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    first_path = tmp_path / "first.mp4"
    second_path = tmp_path / "second.mp4"
    first_path.write_bytes(b"video-content-one")
    second_path.write_bytes(b"video-content-two")
    captures = iter([
        MockCapture([IMAGE], media_positions=[0]),
        MockCapture([IMAGE], media_positions=[0]),
    ])
    monkeypatch.setattr(cv2, "VideoCapture", lambda _path: next(captures))
    processor = VideoProcessor(
        SequenceDetector([
            DetectionResult((person(),)),
            DetectionResult((person(),)),
        ])
    )

    first = processor.process_video(
        first_path,
        "same-caller-source-id",
        recording_start_time=START_TIME,
    )
    second = processor.process_video(
        second_path,
        "same-caller-source-id",
        recording_start_time=START_TIME,
    )

    assert first.source_id == second.source_id
    assert first.detections[0].frame_id != second.detections[0].frame_id
    assert first.detections[0].track_id != second.detections[0].track_id
    assert first.detections[0].id != second.detections[0].id


def test_full_pipeline_replay_is_idempotent_with_persistent_engines(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    first_path = tmp_path / "replay-original.mp4"
    replay_path = tmp_path / "replay-copy.mp4"
    first_path.write_bytes(b"identical-video-content")
    replay_path.write_bytes(b"identical-video-content")
    captures = iter([
        MockCapture([IMAGE, IMAGE], media_positions=[0, 1000]),
        MockCapture([IMAGE, IMAGE], media_positions=[0, 1000]),
    ])
    monkeypatch.setattr(cv2, "VideoCapture", lambda _path: next(captures))
    event_engine = EventEngine()
    security_engine = SecurityEngine(loitering_threshold_seconds=0)
    detector = SequenceDetector([
        DetectionResult((person(),)),
        DetectionResult((person(),)),
        DetectionResult((person(),)),
        DetectionResult((person(),)),
    ])
    processor = VideoProcessor(detector, event_engine, security_engine)

    first = processor.process_video(
        first_path,
        "replay-source",
        recording_start_time=START_TIME,
    )
    replay = processor.process_video(
        replay_path,
        "replay-source",
        recording_start_time=START_TIME + timedelta(days=1),
    )

    assert [detection.id for detection in first.detections] == [
        detection.id for detection in replay.detections
    ]
    assert len(event_engine.events) == 1
    assert len(security_engine.alert_engine.history) == 1
    assert first.alerts == first.alert_history
    assert replay.alerts == ()
    assert len(replay.alert_history) == 1


def test_results_separate_source_alerts_from_cumulative_engine_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captures = iter([
        MockCapture([IMAGE], media_positions=[0]),
        MockCapture([IMAGE], media_positions=[0]),
    ])
    monkeypatch.setattr(cv2, "VideoCapture", lambda _path: next(captures))
    event_engine = EventEngine()
    security_engine = SecurityEngine(loitering_threshold_seconds=0)
    processor = VideoProcessor(
        SequenceDetector([
            DetectionResult((person(),)),
            DetectionResult((person(),)),
        ]),
        event_engine,
        security_engine,
    )

    first = processor.process_video(
        "alert-source-one.mp4",
        "alert-source-one",
        recording_start_time=START_TIME,
    )
    second = processor.process_video(
        "alert-source-two.mp4",
        "alert-source-two",
        recording_start_time=START_TIME,
    )

    assert len(first.alerts) == 1
    assert len(first.alert_history) == 1
    assert len(second.alerts) == 1
    assert len(second.alert_history) == 2
    assert second.alerts[0] is not first.alerts[0]


def test_end_of_video_cleanup_continues_and_retries_only_failed_tracks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captures = iter([
        MockCapture([IMAGE], media_positions=[0]),
        MockCapture([IMAGE], media_positions=[0]),
    ])
    monkeypatch.setattr(cv2, "VideoCapture", lambda _path: next(captures))
    observations = DetectionResult((
        person((0, 0, 2, 2)),
        person((2, 0, 4, 2)),
        person((4, 0, 6, 2)),
    ))
    detector = SequenceDetector([observations, observations])
    trackers: list[IoUTracker] = []

    def make_tracker(source_id: str) -> IoUTracker:
        tracker = IoUTracker(source_id)
        trackers.append(tracker)
        return tracker

    processor = VideoProcessor(detector, tracker_factory=make_tracker)
    original_end_track = processor.track_lifecycle.end_track
    end_calls: list[str] = []
    failure_used = False

    def fail_once(track_id: str) -> None:
        nonlocal failure_used
        end_calls.append(track_id)
        if not failure_used:
            failure_used = True
            raise RuntimeError("injected termination failure")
        original_end_track(track_id)

    monkeypatch.setattr(processor.track_lifecycle, "end_track", fail_once)

    with pytest.raises(VideoProcessingError) as error:
        processor.process_video(
            "cleanup-retry.mp4",
            "cleanup-retry-source",
            recording_start_time=START_TIME,
        )

    assert len(end_calls) == 3
    assert error.value.pending_track_ids == (end_calls[0],)
    assert trackers[0].end_all() == (end_calls[0],)

    result = processor.process_video(
        "cleanup-retry.mp4",
        "cleanup-retry-source",
        recording_start_time=START_TIME,
    )

    assert len(trackers) == 2
    assert trackers[1].end_all() == ()
    assert end_calls.count(end_calls[0]) == 2
    assert all(end_calls.count(track_id) == 1 for track_id in end_calls[1:3])
    assert result.frames_processed == 1


@pytest.mark.parametrize("failure_stage", ["detection", "tracking", "event_security"])
def test_capture_is_released_when_pipeline_stage_raises(
    monkeypatch: pytest.MonkeyPatch,
    failure_stage: str,
) -> None:
    capture = MockCapture([IMAGE])
    install_capture(monkeypatch, capture)

    class FailingTracker:
        def update(self, _observations: tuple[Observation, ...]) -> TrackerUpdate:
            raise RuntimeError("tracker failed")

        def end_all(self) -> tuple[str, ...]:
            return ()

    detector: SequenceDetector
    if failure_stage == "detection":
        detector = SequenceDetector([RuntimeError("detector failed")])
    else:
        detector = SequenceDetector([DetectionResult((person(),))])
    event_engine = EventEngine()
    if failure_stage == "event_security":
        event_engine.process_detections = lambda _detections: (_ for _ in ()).throw(
            RuntimeError("event engine failed")
        )
    tracker_factory = (
        (lambda _source_id: FailingTracker())
        if failure_stage == "tracking"
        else IoUTracker
    )
    processor = VideoProcessor(
        detector,
        event_engine=event_engine,
        tracker_factory=tracker_factory,
    )

    with pytest.raises(VideoProcessingError) as error:
        processor.process_video(
            "failure-stage.mp4",
            f"failure-{failure_stage}",
            recording_start_time=START_TIME,
        )

    assert error.value.stage == failure_stage
    assert error.value.frame_index == 0
    assert capture.released


def test_end_of_video_routes_track_termination_and_preserves_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture([IMAGE], media_positions=[0])
    install_capture(monkeypatch, capture)
    event_engine = EventEngine()
    security_engine = SecurityEngine(loitering_threshold_seconds=0)
    result = VideoProcessor(
        SequenceDetector([DetectionResult((person(),))]),
        event_engine,
        security_engine,
    ).process_video(
        "end.mp4",
        "end-source",
        recording_start_time=START_TIME,
    )

    assert len(event_engine.events) == 1
    assert len(result.alerts) == 1
    assert result.alerts == security_engine.alert_engine.history
    assert not event_engine._events_by_track_id
    assert not security_engine._tracks
    assert capture.released


def test_complete_video_detection_event_security_alert_flow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture(
        [IMAGE, IMAGE],
        media_positions=[0, 1000],
    )
    install_capture(monkeypatch, capture)
    event_engine = EventEngine()
    security_engine = SecurityEngine(loitering_threshold_seconds=1)
    result = VideoProcessor(
        SequenceDetector([
            DetectionResult((person(),)),
            DetectionResult((person((1, 0, 5, 4)),)),
        ]),
        event_engine,
        security_engine,
    ).process_video(
        "full-flow.mp4",
        "full-flow-source",
        recording_start_time=START_TIME,
    )

    assert result.frames_processed == 2
    assert len(result.detections) == 2
    assert all(detection.coordinates is None for detection in result.detections)
    assert len(result.events) == 1
    assert result.events[0].detection_count == 2
    assert len(result.alerts) == 1
    assert "loitering" in result.alerts[0].description.lower()


def test_open_failure_has_source_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = MockCapture([], opened=False)
    install_capture(monkeypatch, capture)
    with pytest.raises(VideoSourceError, match="source_id='unopenable'"):
        with OpenCVVideoReader("missing.mp4", "unopenable"):
            pass
    assert capture.released
