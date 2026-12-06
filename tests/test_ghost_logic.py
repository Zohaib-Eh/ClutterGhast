import math
from cg.ghost.haunt import DragPlan, user_broke
from cg.ghost.sprites import load_sheet

SCREEN = (0, 0, 1920, 1080)


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def test_drag_phases_in_order():
    p = DragPlan((900, 500), (1200, 300), now=0.0, screen=SCREEN, seed=1)
    assert [p.phase(t) for t in (0.1, 0.5, 0.8, 1.2, 2.5)] == ["lock", "swoop", "grab", "drag", "done"]


def test_cursor_only_moves_during_drag():
    p = DragPlan((900, 500), (1200, 300), now=0.0, screen=SCREEN, seed=1)
    assert p.cursor_target(0.1) is None and p.cursor_target(0.5) is None and p.cursor_target(2.5) is None
    assert p.cursor_target(1.2) is not None


def test_drag_distance_and_burst_length():
    for seed in range(20):
        p = DragPlan((900, 500), (1200, 300), now=0.0, screen=SCREEN, seed=seed)
        p.begin_drag((900, 500))
        end = p.cursor_target(p.t_drag + p.drag_s - 1e-6)
        assert 280 <= dist(end, (900, 500)) <= 620
        assert p.drag_s <= 1.5
        assert SCREEN[0] <= end[0] <= SCREEN[2] and SCREEN[1] <= end[1] <= SCREEN[3]


def test_tug_is_small():
    p = DragPlan((900, 500), (950, 520), now=0.0, screen=SCREEN, seed=3, tug=True)
    p.begin_drag((900, 500))
    end = p.cursor_target(p.t_drag + p.drag_s - 1e-6)
    assert 60 <= dist(end, (900, 500)) <= 100


def test_ghost_swoops_to_cursor():
    p = DragPlan((900, 500), (1200, 300), now=0.0, screen=SCREEN, seed=1)
    assert dist(p.ghost_pos(0.1, (900, 500)), (1200, 300)) < 1
    assert dist(p.ghost_pos(p.t_grab, (900, 500)), (900, 500)) < 1


def test_user_broke_threshold():
    assert not user_broke((100, 100), (130, 120))
    assert user_broke((100, 100), (200, 100))


def test_bad_sprite_falls_back(tmp_path):
    f = tmp_path / "bad.png"
    f.write_bytes(b"<html>not an image</html>")
    assert load_sheet(str(f), 64, 64) is None
    assert load_sheet(str(tmp_path / "missing.png"), 64, 64) is None


def test_sheet_with_wrong_frame_size_assumes_4_frames(tmp_path):
    from cg import art
    p = tmp_path / "s.png"
    art.save_png(str(p), art.sheet(size=96))          # 384x96 sheet, config says 64
    frames = load_sheet(str(p), 64, 64)
    assert len(frames) == 4 and frames[0].width() == 96
