import httpx
import pytest
from fastapi.testclient import TestClient

import mock_game_server as mgs
from cg.config import Config
from cg.game import GameClient, GameError, SyncWorker
from cg.points import Ledger

T0 = 1_800_000_000.0


@pytest.fixture
def env(tmp_path):
    mgs.reset()
    http = TestClient(mgs.app, base_url="http://mock")
    cfg = Config(path="", game_url="http://mock", hd_secret=mgs.SECRET)
    client = GameClient(cfg, http=http)
    ledger = Ledger(str(tmp_path / "l.db"))
    unlocked, errors = [], []

    class St:  # the slice of watcher.State the worker touches
        error = ""
        ghost = None
        def __init__(s): s.cfg = cfg
    st = St()
    w = SyncWorker(ledger, client, st, on_unlock=unlocked.append, on_ghost=lambda g: setattr(st, "ghost", g))
    return cfg, client, ledger, w, st, unlocked


def linked(env):
    cfg, client, *_ = env
    r = client.link("000000")
    cfg.player_id, cfg.login_token = r["player_id"], r["login_token"]
    return r


def test_link_ok(env):
    r = linked(env)
    assert r["player_id"] == "DEMO01" and r["name"] and r["login_token"]


def test_link_bad_code_404(env):
    with pytest.raises(GameError) as e:
        env[1].link("123456")
    assert e.value.status == 404


def test_link_bad_secret_401(env):
    env[0].hd_secret = "nope"
    with pytest.raises(GameError) as e:
        env[1].link("000000")
    assert e.value.status == 401


def test_cleanse_syncs_immediately_and_unlocks(env):
    linked(env)
    _, _, ledger, w, st, unlocked = env
    ledger.add(50, "you cleansed your desk", "cleanse", ts=T0)
    w.run_once(T0 + 1)
    assert ledger.unsynced() == []
    assert unlocked and unlocked[0][0]["name"]
    assert st.ghost["xp"] >= 50


def test_clean_minutes_merged_after_5_min(env):
    linked(env)
    _, _, ledger, w, *_ = env
    for i in range(3):
        ledger.add(1, "you kept your desk clean for a minute", "clean_minutes", ts=T0 + i * 60)
    ledger.add(1, "you stayed focused for a minute", "focus", ts=T0)
    w.run_once(T0 + 200)
    assert len(ledger.unsynced()) == 4           # too young to batch
    w.run_once(T0 + 301)
    assert ledger.unsynced() == []
    posts = [p for p in mgs.STATE["log"]]
    assert sorted((p["kind"], p["points"]) for p in posts) == [("clean_minutes", 3), ("focus", 1)]


def test_duplicate_marked_synced(env):
    linked(env)
    _, client, ledger, w, *_ = env
    row = ledger.add(50, "you cleansed your desk", "cleanse", ts=T0)
    client.post_points({**row, "player_id": "DEMO01"})
    w.run_once(T0 + 1)
    assert ledger.unsynced() == []


def test_429_pauses_for_the_day(env):
    linked(env)
    _, _, ledger, w, *_ = env
    mgs.STATE["today"]["DEMO01"] = 1000
    ledger.add(50, "you cleansed your desk", "cleanse", ts=T0)
    w.run_once(T0 + 1)
    assert len(ledger.unsynced()) == 1 and w.paused_until > T0 + 1
    n = len(mgs.STATE["log"])
    w.run_once(T0 + 5)
    assert len(mgs.STATE["log"]) == n             # didn't even try


def test_unknown_player_shows_error(env):
    cfg = env[0]
    cfg.player_id = "NOPE"
    _, _, ledger, w, st, _ = env
    ledger.add(50, "you cleansed your desk", "cleanse", ts=T0)
    w.run_once(T0 + 1)
    assert "not found" in st.error.lower() and len(ledger.unsynced()) == 1


def test_sync_offline_keeps_unsynced(tmp_path):
    def down(request):
        raise httpx.ConnectError("offline")
    cfg = Config(path="", game_url="http://down", player_id="DEMO01")
    client = GameClient(cfg, http=httpx.Client(transport=httpx.MockTransport(down), base_url="http://down"))
    ledger = Ledger(str(tmp_path / "l.db"))
    class St: error = ""; ghost = None; cfg = None
    st = St(); st.cfg = cfg
    w = SyncWorker(ledger, client, st)
    ledger.add(50, "you cleansed your desk", "cleanse", ts=T0)
    w.run_once(T0 + 1)
    assert len(ledger.unsynced()) == 1 and w.retry_at > T0 + 1
    first_gap = w.retry_at - (T0 + 1)
    w.run_once(w.retry_at)
    assert w.retry_at - (T0 + 1 + first_gap) > first_gap   # backoff grows


def test_not_linked_does_nothing(env):
    _, _, ledger, w, *_ = env
    ledger.add(50, "you cleansed your desk", "cleanse", ts=T0)
    w.run_once(T0 + 1)
    assert len(ledger.unsynced()) == 1


def test_mock_rejects_bad_kind_and_secret(env):
    http = TestClient(mgs.app)
    h = {"x-hd-secret": mgs.SECRET}
    body = {"player_id": "DEMO01", "points": 5, "reason": "x", "source": "clutterghast", "event_id": "e1", "kind": "nope"}
    assert http.post("/api/points", json=body, headers=h).status_code == 400
    assert http.post("/api/points", json={**body, "kind": "focus"}, headers={"x-hd-secret": "bad"}).status_code == 401
    assert http.post("/api/points", json={**body, "kind": "focus", "player_id": "X"}, headers=h).status_code == 404


def test_mock_debug_bond_changes_bonded(env):
    http = TestClient(mgs.app)
    http.post("/debug/bond", json={"ghost_id": "g2"})
    p = http.get("/api/player/DEMO01").json()
    assert p["bonded_ghost"]["id"] == "g2" and len(p["roster"]) == 3
