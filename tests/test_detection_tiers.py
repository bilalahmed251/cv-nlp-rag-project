"""Tests for tiered no-helmet detection: confident VIOLATION vs weak REVIEW, and low-confidence labels.

These tests use a fake YOLO model, so they need no model weights or GPU.
"""
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import cv_engine
from cv_engine import CVEngine

NAMES = {0: "Helmet", 1: "NoHelmet", 2: "Jacket", 3: "NoJacket"}
NAMES_WITH_PERSON = {**NAMES, 4: "person"}
BLANK = np.zeros((64, 64, 3), dtype=np.uint8)


class FakeBox:
    def __init__(self, cls_id, conf, xyxy, track_id=None):
        self.cls = [cls_id]
        self.conf = [conf]
        self.xyxy = np.array([xyxy], dtype=float)
        self.id = None if track_id is None else [track_id]


class FakeResult:
    def __init__(self, boxes, frame=BLANK):
        self.boxes = boxes
        self._frame = frame

    def plot(self):
        return self._frame.copy()


class FakeModel:
    def __init__(self, boxes, names=NAMES):
        self.names = names
        self._boxes = boxes
        self.predict_kwargs = None

    def predict(self, frame, **kwargs):
        self.predict_kwargs = kwargs
        return [FakeResult(self._boxes, frame)]


def make_engine(boxes=(), names=NAMES):
    engine = CVEngine.__new__(CVEngine)  # skip __init__: no weights needed
    engine.model = FakeModel(list(boxes), names=names)
    return engine


def build(boxes, review_cutoff=cv_engine.REVIEW_CONF_CUTOFF, safe_zones=None, names=NAMES):
    engine = make_engine(names=names)
    return engine._build_compliance_data(
        [FakeResult(boxes)], safe_zones=safe_zones, review_cutoff=review_cutoff
    )


def test_weak_no_helmet_becomes_review_not_violation():
    detections, workers = build([FakeBox(1, 0.31, [10, 10, 40, 40])])
    assert len(workers) == 1
    assert workers[0]["status"].startswith("REVIEW")
    assert detections[0]["object"] == "Possible Worker WITHOUT Helmet"


def test_confident_no_helmet_is_violation():
    detections, workers = build([FakeBox(1, 0.80, [10, 10, 40, 40])])
    assert workers[0]["status"] == "VIOLATION: Helmet Missing"
    assert detections[0]["object"] == "Worker WITHOUT Helmet"


def test_cutoff_boundary_counts_as_violation():
    _, workers = build([FakeBox(1, cv_engine.REVIEW_CONF_CUTOFF, [10, 10, 40, 40])])
    assert workers[0]["status"] == "VIOLATION: Helmet Missing"


def test_no_cutoff_keeps_old_behaviour_for_stream_and_video_paths():
    _, workers = build([FakeBox(1, 0.31, [10, 10, 40, 40])], review_cutoff=None)
    assert workers[0]["status"] == "VIOLATION: Helmet Missing"


def test_safe_zone_exemption_still_wins_over_review():
    zone = [[[0, 0], [100, 0], [100, 100], [0, 100]]]
    _, workers = build([FakeBox(1, 0.31, [10, 10, 40, 40])], safe_zones=zone)
    assert workers[0]["status"] == "COMPLIANT: Safe Zone Exemption"


def test_review_tier_also_applies_when_a_person_class_exists():
    boxes = [
        FakeBox(4, 0.90, [0, 0, 50, 100], track_id=7),  # person
        FakeBox(1, 0.31, [10, 5, 40, 35]),  # weak no-helmet on the person's head
    ]
    _, workers = build(boxes, names=NAMES_WITH_PERSON)
    assert workers[0]["worker_id"] == 7
    assert workers[0]["status"].startswith("REVIEW")


def test_analyze_image_local_uses_low_floor_and_marks_low_confidence(tmp_path):
    image_path = tmp_path / "site.png"
    cv2.imwrite(str(image_path), BLANK)
    engine = make_engine(
        [
            FakeBox(1, 0.31, [10, 10, 40, 40]),  # weak no-helmet
            FakeBox(3, 0.45, [5, 5, 20, 30]),  # weak no-vest
            FakeBox(3, 0.80, [30, 5, 50, 30]),  # confident no-vest
        ]
    )

    detections, workers, frame = engine.analyze_image_local(str(image_path))

    # The floor is the low tier, not the old 0.4, so a 0.31 detection reaches the report.
    assert engine.model.predict_kwargs["conf"] == cv_engine.IMAGE_CONF_THRESHOLD
    objects = [d["object"] for d in detections]
    assert "Possible Worker WITHOUT Helmet (low confidence)" in objects
    assert "NO Hi-vis Vest (low confidence)" in objects
    assert "NO Hi-vis Vest" in objects  # 80% is not marked
    assert workers[0]["status"].startswith("REVIEW")
    assert frame.shape == (64, 64, 3)
