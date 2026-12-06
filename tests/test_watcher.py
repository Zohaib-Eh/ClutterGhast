from cg.config import Config
import time
from fastapi.testclient import TestClient

from cg import config
from cg.notify import post_ghost
from cg.watcher import State, make_app


def test_notify_ghost_silent_when_down():
    t = time.time()
    post_ghost("/haunt", {"level": 3}, port=1)   # nothing listens on port 1
    assert time.time() - t < 3.0     # Windows retries a refused connect ~2 s; callers run it on threads


def test_mock_score_sets_score():
    st = State(config.Config(path=""))
    c = TestClient(make_app(st))
    assert c.post("/api/mock_score", json={"score": 90}).json()["ok"]
    assert st.mock_score == 90


def test_index_has_no_old_names():
    st = State(config.Config(path=""))
    html = TestClient(make_app(st)).get("/").text
    assert "Clutterghast" in html
    for bad in ("Haunted Desk", "Ghost Buddy", "the game app"):
        assert bad not in html


def test_camera_score_is_smoothed_not_jumpy(monkeypatch):
    from cg import vision, anticheat, watcher
    st = watcher.State(Config(path="", ghost_port=1))
    st.mode = "camera"

    import numpy as np

    class Cam:
        def read(self):
            return np.full((4, 4, 3), 120, np.uint8)
    st.camera = Cam()
    monkeypatch.setattr(anticheat, "check_frame", lambda f, r, c: (True, "ok"))
    raw = iter([100, 0] * 20)
    monkeypatch.setattr(vision, "mess_score", lambda f: next(raw))
    seen = []
    for _ in range(40):
        s, ok, _, _ = st.read_score()
        st.score = s
        seen.append(s)
    assert max(seen[10:]) - min(seen[10:]) < 25            # flicker 0/100 becomes a steady middle
    assert 30 < seen[-1] < 70


def test_furniture_is_not_clutter():
    from cg import vision
    assert {56, 57, 59, 60} <= vision.IGNORE                # chair, couch, bed, dining table
    assert 0 in vision.IGNORE                               # you
