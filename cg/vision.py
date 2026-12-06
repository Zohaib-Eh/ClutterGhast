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


def _load():
    global _model, _model_failed
    if _model is None and not _model_failed:
        try:
            from ultralytics import YOLO
            _model = YOLO(os.path.join(ROOT, "yolov8n.pt"))   # downloads ~6 MB on first run
        except Exception as e:
            print(f"[clutterghast] YOLO unavailable ({e}); using edge-density mess score")
            _model_failed = True


def mess_score(frame):
    """0..100. YOLO: objects that aren't people, plus how much desk they cover."""
    if _model is None and not _model_failed and _loading():
        return None                  # YOLO still loading: don't mix two scoring scales
    m = _model if _model is not None else _yolo()
    h, w = frame.shape[:2]
    if m is not None:
        r = m.predict(frame, imgsz=480, conf=0.25, verbose=False)[0]
        count, area = 0, 0.0
        for cls, (x1, y1, x2, y2) in zip(r.boxes.cls.tolist(), r.boxes.xyxy.tolist()):
            if int(cls) == 0:        # person: you are not clutter
                continue
            count += 1
            area += (x2 - x1) * (y2 - y1) / (w * h)
        return float(min(100.0, 8 * count + 120 * min(area, 1.0)))
    edges = cv2.Canny(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), 80, 160)
    return float(min(100.0, np.count_nonzero(edges) / edges.size * 600))
