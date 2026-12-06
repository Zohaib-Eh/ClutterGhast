import os
import time

import pytest
from fastapi.testclient import TestClient

from cg.config import Config


@pytest.fixture(scope="module")
def qapp():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_load_species_gives_five_two_frame_animations(qapp):
    from cg.ghost.sprites import load_species
    a = load_species("Nib")                     # case-insensitive
    assert set(a) == {"idle", "attack", "hit", "faint", "drag"}
    assert all(len(v) == 2 and v[0].width() == v[0].height() for v in a.values())


def test_unknown_species_is_none(qapp):
    from cg.ghost.sprites import load_species
    assert load_species("not-a-ghost") is None
    assert load_species("../../etc") is None


def test_sheet_to_anims_fills_drag_from_attack(qapp):
    from cg.ghost.sprites import placeholder, sheet_to_anims
    a = sheet_to_anims(placeholder())
    assert set(a) == {"idle", "attack", "hit", "faint", "drag"} and a["drag"] == a["attack"]


def test_overlay_uses_drag_animation_while_dragging(qapp, monkeypatch):
    from cg.ghost import overlay
    g = overlay.GhostOverlay(Config(path=""))
    g.timer.stop()
    g.level = 5
    p = overlay.DragPlan((500, 500), (900, 900), now=0.0, screen=(0, 0, 1920, 1080))
    g.plan = p
    assert g._anim(p.t_drag + 0.1) == "drag"
    assert g._anim(p.t_swoop + 0.1) == "attack"
    g.plan = None
    assert g._anim(1.0) == "idle"


def test_mock_uses_real_cast_and_evolves_along_line():
    import mock_game_server as mgs
    mgs.reset()
    c = TestClient(mgs.app)
    p = c.get("/api/player/DEMO01").json()
    g = p["bonded_ghost"]
    assert g["species"] == "nib" and g["stage"] == 1
    assert c.get(g["sprite_url"].replace(str(c.base_url), "")).status_code == 200
    assert c.get(g["cry_url"].replace(str(c.base_url), "")).status_code == 200
    h = {"x-hd-secret": mgs.SECRET}
    for i in range(3):
        c.post("/api/points", headers=h, json={"player_id": "DEMO01", "points": 100, "reason": "you did it",
                                               "source": "clutterghast", "event_id": f"e{i}", "kind": "focus"})
    g = c.get("/api/player/DEMO01").json()["bonded_ghost"]
    assert g["stage"] == 2 and g["species"] == "murkitten"


def test_species_frames_trimmed_to_the_creature(qapp):
    from cg.ghost.sprites import load_species
    a = load_species("nib")
    f = a["idle"][0]
    assert f.width() == f.height() and f.width() < 60            # padding gone, still square
    opaque = sum(1 for x in range(f.width()) for y in range(f.height()) if f.pixelColor(x, y).alpha() > 16)
    assert opaque / (f.width() * f.height()) > 0.3                # the creature fills the frame
    assert all(fr.size() == f.size() for v in a.values() for fr in v)


def test_startup_loads_linked_ghost_silently(qapp):
    from cg.ghost import overlay
    g = overlay.GhostOverlay(Config(path=""))
    g.timer.stop()
    ghost = {"id": "g1", "name": "Nib", "species": "nib", "stage": 1}
    g.load_now(ghost)
    assert g.key == ("g1", "nib", 1) and g.anim[0] is None and g.speech[0] == ""
    g.on_ghost(ghost)                              # same ghost pushed again: no swap moment
    assert g.anim[0] is None


def test_last_ghost_remembered(tmp_path, monkeypatch):
    from cg import watcher
    monkeypatch.setattr(watcher, "GHOST_FILE", str(tmp_path / "ghost.json"))
    st = watcher.State(Config(path="", ghost_port=1))
    watcher.set_ghost(st, {"id": "g1", "species": "nib", "stage": 1, "name": "Nib"})
    assert watcher.State(Config(path="", player_id="DEMO01")).ghost["id"] == "g1"
    assert watcher.State(Config(path="")).ghost is None          # not linked: no ghost


def test_unlinked_ghost_uses_pack_art_not_old_placeholder(qapp):
    from cg.ghost import overlay, sprites
    g = overlay.GhostOverlay(Config(path=""))
    g.timer.stop()
    assert g.anims["idle"][0].size() == overlay.QPixmap.fromImage(sprites.load_species("glim")["idle"][0]).size()
