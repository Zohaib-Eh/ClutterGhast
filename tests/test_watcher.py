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
