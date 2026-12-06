import cv2
import numpy as np

from cg import vision


def desk(seed=1):
    rng = np.random.default_rng(seed)
    img = np.full((360, 480, 3), (60, 90, 130), np.uint8)              # wooden desk
    img = cv2.add(img, rng.integers(0, 12, img.shape, dtype=np.uint8))  # grain + sensor noise
    cv2.rectangle(img, (300, 40), (460, 140), (40, 40, 40), -1)         # laptop always there
    return img


def with_tissues(img):
    out = img.copy()
    for x, y in [(60, 220), (140, 260), (210, 210), (90, 300), (250, 290)]:
        cv2.ellipse(out, (x, y), (38, 26), 15, 0, 360, (235, 235, 240), -1)   # crumpled white tissue
    return out


def test_tissues_count_as_clutter_against_clean_calibration():
    ref = desk()
    assert vision.change_score(desk(seed=2), ref) < 10                 # same clean desk, new noise
    assert vision.change_score(with_tissues(desk(seed=2)), ref) > 35   # tissues YOLO can't name


def test_lighting_shift_alone_is_not_clutter():
    ref = desk()
    brighter = cv2.convertScaleAbs(desk(seed=3), alpha=1.0, beta=35)
    assert vision.change_score(brighter, ref) < 10


def test_no_calibration_means_no_change_score():
    assert vision.change_score(desk(), None) == 0.0
