"""Reject frames that would fake a clean desk: covered lens, blank wall, camera turned away."""
import cv2
import numpy as np

_orb = cv2.ORB_create(500)
_bf = cv2.BFMatcher(cv2.NORM_HAMMING)


def _small_gray(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (320, int(320 * g.shape[0] / g.shape[1])))


def _hist(img):
    hsv = cv2.cvtColor(cv2.resize(img, (160, 120)), cv2.COLOR_BGR2HSV)
    h = cv2.calcHist([hsv], [0, 1], None, [30, 32], [0, 180, 0, 256])
    return cv2.normalize(h, h).flatten()


def similarity(frame, ref):
    """0..1: half colour-histogram correlation, half ORB feature matches."""
    hc = max(0.0, cv2.compareHist(_hist(frame), _hist(ref), cv2.HISTCMP_CORREL))
    _, d1 = _orb.detectAndCompute(_small_gray(frame), None)
    _, d2 = _orb.detectAndCompute(_small_gray(ref), None)
    good = 0
    if d1 is not None and d2 is not None and len(d1) > 1 and len(d2) > 1:
        for pair in _bf.knnMatch(d1, d2, k=2):
            if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance:
                good += 1
    return 0.5 * hc + 0.5 * min(1.0, good / 60)


def check_frame(frame, ref, cfg):
    """-> (valid, reason). reason in: ok, too dark, too uniform, not your desk."""
    g = _small_gray(frame)
    if g.mean() < cfg.dark_thresh:
        return False, "too dark"
    if g.var() < cfg.var_thresh:
        return False, "too uniform"
    if ref is not None and similarity(frame, ref) < cfg.sim_thresh:
        return False, "not your desk"
    return True, "ok"
