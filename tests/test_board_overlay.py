import os

import pytest

from cg import tidy
from cg.config import Config


@pytest.fixture(scope="module")
def qapp():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ghost(qapp, tmp_path, monkeypatch):
    from cg.ghost import overlay
    d = tidy.make_demo(str(tmp_path / "demo"))
    g = overlay.GhostOverlay(Config(path="", demo_dir=d))
    g.timer.stop()
    g.show()
    monkeypatch.setattr(overlay.QCursor, "setPos", lambda *a: None)
    monkeypatch.setattr(overlay, "idle_seconds", lambda: 100.0)
    g.demo = d
    return g, overlay


def loose(d):
    return [n for n in os.listdir(d) if os.path.isfile(os.path.join(d, n)) and not n.startswith(".")]


def test_first_press_previews_second_press_runs(ghost):
    g, ov = ghost
    g.tidy_key()
    assert g.board is not None and g.board.prompt and g.plan is None
    assert len(loose(g.demo)) == len(tidy.DEMO_FILES)            # preview moves nothing
    g.tidy_key()
    assert isinstance(g.plan, ov.BoardPlan)


def test_refused_when_messy(ghost):
    g, _ = ghost
    g.level = 4
    g.tidy_key()
    assert g.board is None and "Clean your desk first" in g.speech[0]


def test_running_board_moves_every_file_and_undo_restores(ghost):
    g, ov = ghost
    g.tidy_key(); g.tidy_key()
    p = g.plan
    g._run_plan(p.t_end + 0.01, (0, 0))
    assert loose(g.demo) == []
    g._run_plan(p.t_end + p.OUTRO + 0.1, (0, 0))
    assert g.plan is None and "undo" in g.speech[0].lower()
    assert tidy.undo(g.demo)["restored"] == len(tidy.DEMO_FILES)


def test_input_stops_board_and_keeps_what_moved(ghost):
    g, ov = ghost
    g.tidy_key(); g.tidy_key()
    p = g.plan
    g._run_plan(p.t_items + p.per * 3 + 0.01, (0, 0))          # 3 files sorted
    ov.idle_seconds = lambda: 0.0                              # you touched the mouse
    g.plan.t0 -= 5
    g.tick()
    assert g.plan is None
    assert len(loose(g.demo)) == len(tidy.DEMO_FILES) - 3
    assert tidy.undo(g.demo)["restored"] == 3
