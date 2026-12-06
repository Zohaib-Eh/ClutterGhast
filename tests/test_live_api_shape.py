"""Shapes from the real Ghost Duel API reference (docs: link returns bonded_ghost, unlocked = milestones...)."""
from fastapi.testclient import TestClient

from cg.config import Config
from cg import watcher
from cg.ghost.overlay import xp_frac


class FakeClient:
    def link(self, code):
        return {"player_id": "DEMO01", "name": "Desk Demo", "login_token": "tok",
                "bonded_ghost": {"id": "g_4bee81b6ea", "name": "Sir Steeps", "species": "kettle", "stage": 1,
                                 "level": 2, "xp": 50, "xp_to_next": 150}}

    def get_player(self):
        return None                                   # e.g. tunnel hiccup right after linking


def test_link_uses_bonded_ghost_from_link_response(tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "GHOST_FILE", str(tmp_path / "g.json"))
    st = watcher.State(Config(path="", ghost_port=1))
    st.client = FakeClient()
    r = TestClient(watcher.make_app(st)).post("/api/link", json={"code": "000000"})
    assert r.json()["name"] == "Desk Demo"
    assert st.ghost["name"] == "Sir Steeps" and st.linked_name == "Desk Demo"


def test_streak_event_sends_streak_days(tmp_path):
    from cg.game import SyncWorker
    from cg.points import Ledger
    sent = []

    class C:
        def post_points(self, ev):
            sent.append(ev); return 200, {"ok": True}
    led = Ledger(str(tmp_path / "l.db"))
    led.meta_set("streak_day", "3")
    led.add(75, "you're on a 3-day clean streak", "streak", ts=1.0)

    class St:
        error = ""; cfg = Config(path="", player_id="DEMO01")
    SyncWorker(led, C(), St()).run_once(2.0)
    assert sent[0]["streak_days"] == 3


def test_post_points_body_includes_streak_days():
    import httpx
    from cg.game import GameClient
    seen = {}

    def h(req):
        import json
        seen.update(json.loads(req.content)); return httpx.Response(200, json={"ok": True})
    c = GameClient(Config(path="", player_id="DEMO01"), http=httpx.Client(transport=httpx.MockTransport(h)))
    c.post_points({"points": 75, "reason": "r", "event_id": "e", "kind": "streak", "streak_days": 3})
    assert seen["streak_days"] == 3 and seen["kind"] == "streak"


def test_unlocked_milestone_strings_become_souls():
    assert watcher.soul_of("first_cleanse") == {"name": "First Cleanse"}
    s = {"species": "fluff", "name": "Fluff"}
    assert watcher.soul_of(s) == s


def test_xp_bar_uses_xp_to_next():
    assert xp_frac({"xp": 50, "xp_to_next": 150}) == 0.25
    assert xp_frac({"xp": 250}) == 0.5
    assert xp_frac({}) == 0
