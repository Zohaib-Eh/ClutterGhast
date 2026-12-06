"""Camera input (DroidCam URL or webcam index) and the mess score."""
import os
import threading
import time

import cv2
import numpy as np

from cg.config import ROOT

RETRY_S = 1.0
TIMEOUT_MS = 3000          # don't let a dead DroidCam stall reconnects for 30 s


class Camera:
    """Reads on its own thread and keeps only the newest frame, so MJPEG never lags behind."""

    def __init__(self, src):
        self.src = src
        self.frame = None
        self.stamp = 0.0
        self.alive = True
        threading.Thread(target=self._run, daemon=True, name="camera").start()
        threading.Thread(target=_yolo, daemon=True, name="yolo-warmup").start()

    def _open(self):
        s = str(self.src).strip()
        if s.isdigit():
            return cv2.VideoCapture(int(s), cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY)
        return cv2.VideoCapture(s, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, TIMEOUT_MS,
                                                     cv2.CAP_PROP_READ_TIMEOUT_MSEC, TIMEOUT_MS])

    def _run(self):
        while self.alive:
            cap = None
            try:
                cap = self._open()
                while self.alive and cap.isOpened():
                    ok, f = cap.read()
                    if not ok:
                        break
                    self.frame, self.stamp = f, time.time()
            except Exception as e:
                print(f"[clutterghast] camera error: {e}")
            finally:
                if cap is not None:
                    cap.release()
            time.sleep(RETRY_S)      # DroidCam dropped: retry

    def stop(self):
        self.alive = False

    def read(self):
        if self.frame is None or time.time() - self.stamp > 3:
            return None              # no fresh frame = camera offline
        return self.frame


_model = None
_model_failed = False
_lock = threading.Lock()


def _loading():
    return _lock.locked()


def _yolo():
    global _model, _model_failed
    with _lock:
        _load()
    return _model


# YOLO-World: open vocabulary, so it can look for clutter COCO-trained YOLO has no class for.
CLUTTER = ["tissue", "crumpled paper", "paper", "wrapper", "plastic bag", "cup", "mug", "bottle", "can",
           "plate", "food", "cable", "pen", "book", "clothes", "box", "snack packet", "person"]
IGNORE = {CLUTTER.index("person"), CLUTTER.index("book"), CLUTTER.index("box")}   # you; "book" = your laptop screen on camera
SOFT = {CLUTTER.index(n) for n in ("tissue", "crumpled paper", "paper", "wrapper", "plastic bag", "snack packet")}
SOFT_CONF, HARD_CONF = 0.06, 0.25   # YOLO-World is shy about tissues: trust it lower for soft clutter
WORLD = os.path.join(ROOT, "clutter-world.pt")   # yolov8s-worldv2 with CLUTTER baked in (no CLIP at runtime)


def build_world():
    """One-off: needs `pip install git+https://github.com/ultralytics/CLIP.git` and ~350 MB of downloads."""
    from ultralytics import YOLOWorld
    m = YOLOWorld(os.path.join(ROOT, "yolov8s-worldv2.pt"))
    m.set_classes(CLUTTER)
    m.save(WORLD)


def _load():
    global _model, _model_failed
    if _model is None and not _model_failed:
        try:
            from ultralytics import YOLO
            if not os.path.exists(WORLD):
                build_world()
            _model = YOLO(WORLD)
        except Exception as e:
            print(f"[clutterghast] YOLO-World unavailable ({e}); using edge-density mess score")
            _model_failed = True


def _norm(img):
    g = cv2.cvtColor(cv2.resize(img, (160, 120), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    g = cv2.GaussianBlur(g, (9, 9), 0).astype(np.int16)
    return g - int(np.median(g))                   # cancel lights / auto-exposure shifting everything


def change_score(frame, ref):
    """0..100: how much of the desk differs from your clean calibration shot. Catches what YOLO can't
    name (tissues, paper, wrappers). 25% of the view changed = 100."""
    if ref is None:
        return 0.0
    diff = np.abs(_norm(frame) - _norm(ref)).astype(np.uint8)
    mask = cv2.morphologyEx((diff > 30).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return float(min(100.0, mask.mean() * 400))


def mess_score(frame):
    """0..100. YOLO: objects that aren't people, plus how much desk they cover."""
    if _model is None and not _model_failed and _loading():
        return None                  # YOLO still loading: don't mix two scoring scales
    m = _model if _model is not None else _yolo()
    h, w = frame.shape[:2]
    if m is not None:
        r = m.predict(frame, imgsz=640, conf=SOFT_CONF, verbose=False)[0]
        count, area = 0, 0.0
        for cls, p, (x1, y1, x2, y2) in zip(r.boxes.cls.tolist(), r.boxes.conf.tolist(), r.boxes.xyxy.tolist()):
            c = int(cls)
            frac = (x2 - x1) * (y2 - y1) / (w * h)
            if c in IGNORE or (c not in SOFT and p < HARD_CONF) or frac > 0.35:
                continue                                         # >35% of frame = the desk itself, not clutter
            count += 1
            area += min(0.15, frac)                              # one huge box can't max the score
        return float(min(100.0, 12 * count + 150 * min(area, 1.0)))
    edges = cv2.Canny(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), 80, 160)
    return float(min(100.0, np.count_nonzero(edges) / edges.size * 600))
