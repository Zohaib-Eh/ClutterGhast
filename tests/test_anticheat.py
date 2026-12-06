import numpy as np
import cv2
from cg.config import Config
from cg.anticheat import check_frame

CFG = Config(path="")


def desk(seed=1):
    """A busy desk-like frame: random rectangles on a wood-ish base."""
    rng = np.random.default_rng(seed)
    img = np.full((240, 320, 3), (60, 90, 130), np.uint8)
    for _ in range(40):
        x, y = rng.integers(0, 300), rng.integers(0, 220)
        cv2.rectangle(img, (x, y), (x + rng.integers(10, 60), y + rng.integers(10, 60)),
                      tuple(int(c) for c in rng.integers(0, 255, 3)), -1)
    return img


def test_black_frame_too_dark():
    assert check_frame(np.zeros((240, 320, 3), np.uint8), None, CFG) == (False, "too dark")


def test_flat_gray_too_uniform():
    assert check_frame(np.full((240, 320, 3), 128, np.uint8), None, CFG) == (False, "too uniform")


def test_same_desk_ok():
    d = desk()
    noisy = cv2.add(d, np.random.default_rng(9).integers(0, 12, d.shape, dtype=np.uint8))
    assert check_frame(noisy, d, CFG) == (True, "ok")


def test_other_scene_not_your_desk():
    other = np.tile(np.linspace(0, 255, 320, dtype=np.uint8), (240, 1))
    other = cv2.merge([other, 255 - other, other])
    cv2.circle(other, (160, 120), 60, (0, 0, 255), -1)
    assert check_frame(other, desk(), CFG) == (False, "not your desk")


def test_no_reference_only_basic_checks():
    assert check_frame(desk(), None, CFG) == (True, "ok")


def test_camera_loop_survives_read_failure(monkeypatch):
    import threading
    from cg.watcher import State, run_loop

    class FakeCam:
        n = 0
        def read(self):
            self.n += 1
            return None if self.n <= 3 else desk()

    cfg = Config(path="", camera="fake", ghost_port=1)
    st = State(cfg)
    st.camera = FakeCam()
    import cg.vision as vision
    monkeypatch.setattr(vision, "mess_score", lambda f: 42.0)
    stop = threading.Event()
    th = threading.Thread(target=run_loop, args=(st, stop, 0.01), daemon=True)
    th.start()
    import time
    t = time.time()
    while st.camera.n < 6 and time.time() - t < 3:
        time.sleep(0.01)
    stop.set(); th.join(1)
    assert st.camera.n >= 6 and st.valid and st.score == 42.0
