import math
import time

from cg.ghost.brain import decide, HeartPlan, idle_seconds
from cg.points import Ledger

SCREEN = (0, 0, 1920, 1080)


def test_idle_seconds_is_a_number():
    assert idle_seconds() >= 0


def test_decide_table():
    away, active = 70, 1
    assert decide(0, active, 60, away_done=False) == "home"
    assert decide(2, active, 60, away_done=False) == "home"
    assert decide(1, away, 60, away_done=False) == "good_visit"
    assert decide(1, away, 60, away_done=True) == "home"        # once per away stretch
    assert decide(3, active, 60, away_done=False) == "home"
    assert decide(4, active, 60, away_done=False) == "haunt"
    assert decide(5, active, 60, away_done=False) == "haunt"
    assert decide(5, away, 60, away_done=False) == "home"       # messy + away: sulk, cursor untouched
    assert decide(5, 20, 60, away_done=False) == "home"         # neither working nor away


def test_heart_plan_phases_and_shape():
    p = HeartPlan((900, 500), (1800, 1000), now=0.0, screen=SCREEN)
    assert p.phase(0.1) == "fly" and p.cursor_target(0.1) is None
    p.begin_trace((900, 500))
    pts = [p.cursor_target(p.t_trace + p.trace_s * i / 40) for i in range(40)]
    assert all(pt is not None for pt in pts)
    xs, ys = [x for x, _ in pts], [y for _, y in pts]
    assert 60 <= max(xs) - min(xs) <= 200 and 60 <= max(ys) - min(ys) <= 200
    assert math.hypot(pts[0][0] - 900, pts[0][1] - 500) < 2          # starts where the cursor is
    assert p.phase(p.t_end + 0.1) == "done"


def test_heart_stays_on_screen_near_corner():
    p = HeartPlan((5, 5), (1800, 1000), now=0.0, screen=SCREEN)
    p.begin_trace((5, 5))
    for i in range(50):
        x, y = p.cursor_target(p.t_trace + p.trace_s * i / 50)
        assert 0 <= x < 1920 and 0 <= y < 1080


def test_points_since(tmp_path):
    led = Ledger(str(tmp_path / "l.db"))
    led.add(5, "you did a thing", "focus", ts=100)
    led.add(3, "you did a thing", "focus", ts=200)
    assert led.points_since(150) == 3
