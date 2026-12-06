import os
import threading
import time

import numpy as np
import pytest

from cg import tidy
from cg.config import Config


def test_second_empty_tidy_keeps_undo_log(tmp_path):
    d = tidy.make_demo(str(tmp_path / "demo"))
    tidy.apply(d, tidy.preview(d)["token"])
    assert tidy.apply(d, tidy.preview(d)["token"])["moved"] == 0
    assert tidy.undo(d)["restored"] == len(tidy.DEMO_FILES)


def test_make_demo_never_marks_a_real_folder(tmp_path):
    real = tmp_path / "Downloads"
    real.mkdir()
    (real / "taxes.pdf").write_text("x")
    tidy.make_demo(str(real))
    assert not (real / tidy.MARKER).exists()
    assert os.listdir(real) == ["taxes.pdf"]


def test_engine_survives_concurrent_boost(tmp_path):
    from cg.points import Ledger, PointsEngine
    e = PointsEngine(Ledger(str(tmp_path / "l.db")))
    errors, stop = [], threading.Event()

    def boost():
        while not stop.is_set():
            try:
                e.force_cleanse(time.time())
                e.set_focus(True, time.time()); e.set_focus(False, time.time())
            except Exception as ex:
                errors.append(ex)

    th = threading.Thread(target=boost); th.start()
    t, end = 0.0, time.time() + 1.0
    try:
        while time.time() < end:
            t += 1
            e.tick(t, 80 if int(t) % 2 else 10, 2, True)
    except Exception as ex:
        errors.append(ex)
    stop.set(); th.join()
    assert errors == []


def test_camera_thread_survives_open_exception(monkeypatch):
    from cg import vision
    monkeypatch.setattr(vision, "_yolo", lambda: None)
    calls = {"n": 0}

    class Cap:
        def isOpened(self): return True
        def read(self): return True, np.zeros((4, 4, 3), np.uint8)
        def release(self): pass

    def opener(self):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        return Cap()

    monkeypatch.setattr(vision.Camera, "_open", opener)
    monkeypatch.setattr(vision, "RETRY_S", 0.01)
    cam = vision.Camera("http://x")
    t = time.time()
    while cam.read() is None and time.time() - t < 2:
        time.sleep(0.01)
    ok = cam.read() is not None
    cam.stop()
    time.sleep(0.05)
    assert ok


def _run(monkeypatch, cam, secs=0.4):
    from cg import watcher
    posts = []
    monkeypatch.setattr(watcher, "post_ghost_bg", lambda path, body, port=0: posts.append((path, body)))
    monkeypatch.setattr(watcher, "HAUNT_REPOST_S", 0.05)
    st = watcher.State(Config(path="", camera="fake"))
    st.camera = cam
    stop = threading.Event()
    th = threading.Thread(target=watcher.run_loop, args=(st, stop, 0.01), daemon=True)
    th.start(); time.sleep(secs); stop.set(); th.join(1)
    return posts


def test_haunt_level_reposted_periodically(monkeypatch):
    class Cam:
        def read(self): return None
    posts = _run(monkeypatch, Cam())
    assert sum(1 for p, _ in posts if p == "/haunt") >= 3


def test_camera_offline_is_not_suspicious(monkeypatch):
    class Cam:
        def read(self): return None
    posts = _run(monkeypatch, Cam())
    assert not any(b.get("type") == "suspicious" for p, b in posts if p == "/event")


@pytest.fixture(scope="module")
def qapp():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_hidden_ghost_never_grabs(qapp, monkeypatch):
    from cg.ghost import overlay
    g = overlay.GhostOverlay(Config(path=""))
    g.timer.stop()
    g.level, g.next_haunt = 5, 0
    g.hide()
    moved = []
    monkeypatch.setattr(overlay.QCursor, "setPos", lambda *a: moved.append(a))
    for _ in range(5):
        g.tick()
    assert g.plan is None and moved == []


def _ghost(qapp, monkeypatch, level, idle, demo=None):
    from cg.ghost import overlay
    opened = []

    class FakeExplorer:                        # never touch the real Desktop in tests
        def __init__(self, d, say=None):
            from cg import tidy
            self.run = tidy.TidyRun(d)
            self.stop = False

        def open(self):
            opened.append(1)
            return True

        def tidy_all(self, on_step=lambda n: None):
            return 0, False
    monkeypatch.setattr(overlay, "ExplorerTidy", FakeExplorer)
    g = overlay.GhostOverlay(Config(path="", idle_s=60, demo_dir=demo or "/nonexistent-demo"))
    g.timer.stop()
    g.show()
    g.level, g.next_haunt = level, 0
    g.opened = opened
    monkeypatch.setattr(overlay, "idle_seconds", lambda: idle)
    monkeypatch.setattr(overlay.QCursor, "setPos", lambda *a: None)
    return g, overlay


def test_tidy_and_away_grabs_cursor_to_tidy_explorer_once(qapp, monkeypatch, tmp_path):
    from cg import tidy
    g, ov = _ghost(qapp, monkeypatch, 0, 100, demo=tidy.make_demo(str(tmp_path / "d")))
    g.tick()
    assert isinstance(g.plan, ov.ExplorerPlan)             # no heart: straight to the folder
    assert not isinstance(g.plan, ov.HeartPlan)
    g.plan = None
    g.tick()
    assert g.plan is None                      # once per away stretch


def test_tidy_and_away_with_nothing_to_sort_just_says_so(qapp, monkeypatch):
    g, ov = _ghost(qapp, monkeypatch, 0, 100)
    g.tick()
    assert g.plan is None and g.opened == []


def test_messy_and_away_leaves_cursor_alone(qapp, monkeypatch):
    g, _ = _ghost(qapp, monkeypatch, 5, 100)
    g.tick()
    assert g.plan is None


def test_messy_and_working_haunts(qapp, monkeypatch):
    g, ov = _ghost(qapp, monkeypatch, 5, 0.5)
    g.tick()
    assert isinstance(g.plan, ov.DragPlan)


def test_tidy_and_working_stays_home(qapp, monkeypatch):
    g, _ = _ghost(qapp, monkeypatch, 1, 0.5)
    g.tick()
    assert g.plan is None


def test_speech_bubble_has_text(qapp):
    from cg.ghost import overlay
    g = overlay.GhostOverlay(Config(path=""))
    g.timer.stop(); g.show(); g.tick()
    blank = g.grab().toImage()
    g.say("You have been away... let me borrow this.")
    img = g.grab().toImage()
    dark = sum(1 for x in range(0, img.width(), 2) for y in range(0, img.height(), 2)
               if img.pixelColor(x, y).alpha() > 200 and img.pixelColor(x, y).lightness() < 80)
    dark0 = sum(1 for x in range(0, blank.width(), 2) for y in range(0, blank.height(), 2)
                if blank.pixelColor(x, y).alpha() > 200 and blank.pixelColor(x, y).lightness() < 80)
    assert dark - dark0 > 40          # navy text pixels inside the bubble


def test_demo_cue_hushes_random_lines_and_camera_nagging(qapp, monkeypatch):
    g, ov = _ghost(qapp, monkeypatch, 4, 0.5)
    g.cue("Now make a MESS.")
    g.next_line = 0
    g.tick()
    assert g.speech[0] == "Now make a MESS."
    g.on_event({"type": "suspicious", "text": "not your desk"})
    assert g.speech[0] == "Now make a MESS."


def test_demo_cue_stops_away_visit_from_starting_on_its_own(qapp, monkeypatch, tmp_path):
    from cg import tidy
    g, ov = _ghost(qapp, monkeypatch, 0, 100, demo=tidy.make_demo(str(tmp_path / "d")))
    g.cue("Now make a MESS.")
    g.tick()
    assert g.plan is None and g.opened == []                # idle + tidy desk, but the script is in charge
