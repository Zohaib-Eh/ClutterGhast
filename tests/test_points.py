import datetime as dt
import numpy as np
import pytest
from cg.points import Ledger, PointsEngine

DAY = dt.datetime(2026, 12, 6, 10, 0).timestamp()


@pytest.fixture
def eng(tmp_path):
    events = []
    e = PointsEngine(Ledger(str(tmp_path / "l.db")), events.append, snap_dir=str(tmp_path / "snaps"))
    e.events = events
    return e


def run(e, start, secs, score, level, valid=True, step=1.0, frame=None):
    t = start
    while t < start + secs:
        e.tick(t, score, level, valid, frame)
        t += step
    return t


def kinds(e):
    return [r["kind"] for r in e.ledger.recent(50)][::-1]


def test_clean_minute_and_first_streak(eng):
    run(eng, DAY, 61, 5, 0)
    assert kinds(eng) == ["clean_minutes", "streak"]
    assert eng.ledger.total() == 1 + 25


def test_messy_earns_nothing(eng):
    run(eng, DAY, 130, 70, 4)
    assert eng.ledger.total() == 0


def test_invalid_frames_earn_nothing(eng):
    run(eng, DAY, 130, 5, 0, valid=False)
    assert eng.ledger.total() == 0


def test_invalid_frame_resets_clean_timer(eng):
    t = run(eng, DAY, 40, 5, 0)
    eng.tick(t, 5, 0, False)
    run(eng, t + 1, 40, 5, 0)
    assert "clean_minutes" not in kinds(eng)


def test_cleanse_on_drop_of_30_within_60s(eng):
    f = np.zeros((10, 10, 3), np.uint8)
    t = run(eng, DAY, 20, 80, 5, frame=f)
    run(eng, t, 5, 45, 2, frame=f)
    assert kinds(eng).count("cleanse") == 1
    ev = [e for e in eng.events if e.get("type") == "cleansed"][0]
    assert ev["points"] == 50 and ev["before"].endswith("_before.jpg") and ev["after"].endswith("_after.jpg")


def test_no_cleanse_for_small_drop(eng):
    t = run(eng, DAY, 20, 60, 3)
    run(eng, t, 5, 35, 2)
    assert "cleanse" not in kinds(eng)


def test_cleanse_cooldown_5_min(eng):
    t = run(eng, DAY, 10, 80, 5)
    t = run(eng, t, 5, 40, 2)
    t = run(eng, t, 60, 85, 5)
    t = run(eng, t, 5, 40, 2)          # ~70 s later: still cooling down
    assert kinds(eng).count("cleanse") == 1
    t = run(eng, t + 300, 10, 85, 5)
    run(eng, t, 5, 40, 2)
    assert kinds(eng).count("cleanse") == 2


def test_streak_day_two(eng):
    eng.ledger.meta_set("streak_date", "2026-12-05")
    eng.ledger.meta_set("streak_day", "1")
    run(eng, DAY, 61, 5, 0)
    s = [r for r in eng.ledger.recent(10) if r["kind"] == "streak"][0]
    assert s["points"] == 50


def test_streak_capped_at_5(eng):
    eng.ledger.meta_set("streak_date", "2026-12-05")
    eng.ledger.meta_set("streak_day", "9")
    run(eng, DAY, 61, 5, 0)
    assert [r for r in eng.ledger.recent(10) if r["kind"] == "streak"][0]["points"] == 125


def test_streak_once_per_day(eng):
    run(eng, DAY, 200, 5, 0)
    assert kinds(eng).count("streak") == 1


def test_focus_minutes(eng):
    eng.set_focus(True, DAY)
    run(eng, DAY, 125, 70, 4)
    eng.set_focus(False, DAY + 125)
    assert kinds(eng).count("focus") == 2


def test_force_cleanse_bypasses_cooldown(eng):
    eng.force_cleanse(DAY)
    eng.force_cleanse(DAY + 1)
    assert kinds(eng).count("cleanse") == 2


def test_reasons_second_person(eng):
    run(eng, DAY, 61, 5, 0)
    assert all(r["reason"].lower().startswith(("you", "your")) for r in eng.ledger.recent(10))


def test_ledger_row_shape(eng):
    r = eng.ledger.add(3, "you did a thing", "focus")
    assert set(r) >= {"event_id", "ts", "points", "reason", "kind", "synced"}
    assert len(r["event_id"]) == 36 and r["synced"] == 0
    assert eng.ledger.unsynced("focus")[0]["event_id"] == r["event_id"]
    eng.ledger.mark_synced([r["event_id"]])
    assert eng.ledger.unsynced("focus") == []
