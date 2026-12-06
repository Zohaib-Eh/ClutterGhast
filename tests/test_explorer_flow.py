import os
import time

import pytest

from cg import tidy
from cg.config import Config


@pytest.fixture(scope="module")
def qapp():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class FakeExplorer:
    opened = True

    def __init__(self, demo_dir, say=None):
        self.run = tidy.TidyRun(demo_dir)

    def open(self):
        return FakeExplorer.opened

    def tidy_all(self, on_step=lambda n: None):
        for n, _ in self.run.moves:
            self.run.step(n)
        return len(self.run.done), False


def pump(qapp, cond, secs=3):
    t = time.time()
    while not cond() and time.time() - t < secs:
        qapp.processEvents()
        time.sleep(0.01)
    return cond()


@pytest.fixture
def ghost(qapp, tmp_path, monkeypatch):
    from cg.ghost import overlay
    d = tidy.make_demo(str(tmp_path / "demo"))
    monkeypatch.setattr(overlay, "ExplorerTidy", FakeExplorer)
    monkeypatch.setattr(overlay.QCursor, "setPos", lambda *a: None)
    g = overlay.GhostOverlay(Config(path="", demo_dir=d))
    g.timer.stop()
    g.show()
    FakeExplorer.opened = True
    return g, overlay, d


def test_press_opens_explorer_then_second_press_tidies(qapp, ghost):
    g, ov, d = ghost
    g.tidy_key()
    assert pump(qapp, lambda: g.explorer is not None and g.plan is None)
    assert "again" in g.speech[0]
    g.tidy_key()
    assert isinstance(g.plan, ov.ExplorerPlan)
    assert pump(qapp, lambda: g.plan.finished)
    g._run_plan(time.monotonic(), (0, 0))
    assert g.plan is None and "undo" in g.speech[0].lower()
    assert tidy.undo(d)["restored"] == len(tidy.DEMO_FILES)


def test_says_so_when_explorer_unavailable_and_moves_nothing(qapp, ghost):
    g, ov, d = ghost
    FakeExplorer.opened = False
    g.tidy_key()
    assert pump(qapp, lambda: "Explorer" in g.speech[0])
    assert g.board is None and g.plan is None
    assert len([n for n in os.listdir(d) if not n.startswith(".") and os.path.isfile(os.path.join(d, n))])         == len(tidy.DEMO_FILES)
