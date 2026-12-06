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


def test_clutter_vocabulary_looks_for_tissues_and_ignores_you():
    from cg import vision
    assert {"tissue", "crumpled paper", "wrapper"} <= set(vision.CLUTTER)
    assert vision.CLUTTER.index("person") in vision.IGNORE
    assert vision.CLUTTER.index("tissue") in vision.SOFT and vision.SOFT_CONF < vision.HARD_CONF


def test_one_app_page_frames_duel_logged_in_and_desk():
    from cg import watcher
    st = watcher.State(Config(path="", ghost_port=1, player_id="DEMO01", login_token="tok",
                              game_url="http://127.0.0.1:8787"))
    page = TestClient(watcher.make_app(st)).get("/app").text
    assert 'src="http://127.0.0.1:8787/?player=DEMO01&amp;t=tok"' in page and 'src="/"' in page
