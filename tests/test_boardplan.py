import math
from cg.ghost.boardplan import BoardPlan

ITEMS = [("a.png", (100, 100), (500, 600)), ("b.txt", (300, 150), (700, 600)), ("c.zip", (200, 300), (900, 600))]


def d(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def test_drops_each_file_once_in_order():
    p = BoardPlan(ITEMS, cursor=(0, 0), now=0.0)
    dropped, t = [], 0.0
    while p.phase(t) != "done":
        dropped += p.poll(t)
        t += 0.02
    dropped += p.poll(t)
    assert dropped == ["a.png", "b.txt", "c.zip"]


def test_cursor_reaches_item_then_folder():
    p = BoardPlan(ITEMS, cursor=(0, 0), now=0.0)
    s = p.t_items
    assert d(p.cursor_target(s + p.per * p.PICK), (100, 100)) < 2      # at the file when it picks it up
    assert d(p.cursor_target(s + p.per - 1e-4), (500, 600)) < 3        # at its folder when it drops it
    assert p.holding(s + p.per * 0.6) == "a.png"
    assert p.holding(s + p.per * 0.1) is None


def test_intro_moves_cursor_to_first_file():
    p = BoardPlan(ITEMS, cursor=(0, 0), now=0.0)
    assert p.phase(0.1) == "intro"
    assert d(p.cursor_target(p.t_items - 1e-4), (100, 100)) < 3


def test_outro_then_done_and_no_cursor_after():
    p = BoardPlan(ITEMS, cursor=(0, 0), now=0.0)
    end = p.t_items + 3 * p.per
    assert p.phase(end + 0.1) == "outro" and p.cursor_target(end + 0.1) is None
    assert p.phase(end + p.OUTRO + 0.1) == "done"


def test_empty_plan_is_done_quickly():
    p = BoardPlan([], cursor=(0, 0), now=0.0)
    assert p.phase(p.t_items + p.OUTRO + 0.1) == "done"
