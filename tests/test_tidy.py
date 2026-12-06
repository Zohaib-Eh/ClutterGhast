import os
import pytest
from cg import tidy


@pytest.fixture
def demo(tmp_path):
    d = tmp_path / "demo"
    d.mkdir()
    (d / tidy.MARKER).write_text("")
    for n in ("cat.png", "notes.txt", "report.pdf", "src.py", "pack.zip", "weird.xyz", "Images"):
        (d / n).write_text(n) if n != "Images" else (d / n).mkdir()
    (d / "Images" / "cat.png").write_text("existing")
    return d


def files(d):
    return sorted(os.path.relpath(os.path.join(r, f), d) for r, _, fs in os.walk(d) for f in fs)


def test_preview_moves_nothing(demo):
    before = files(demo)
    p = tidy.preview(str(demo))
    assert p["token"] and len(p["moves"]) == 6
    assert files(demo) == before


def test_apply_and_undo_round_trip(demo):
    before = files(demo)
    p = tidy.preview(str(demo))
    assert tidy.apply(str(demo), p["token"])["moved"] == 6
    after = files(demo)
    assert os.path.join("Images", "cat (1).png") in after          # never overwrites
    assert os.path.join("Docs", "notes.txt") in after and os.path.join("Other", "weird.xyz") in after
    assert len(after) == len(before) + 1                            # +undo log, nothing deleted
    assert tidy.undo(str(demo))["restored"] == 6
    assert files(demo) == before


def test_tidy_refuses_without_marker(tmp_path):
    (tmp_path / "a.png").write_text("x")
    with pytest.raises(tidy.TidyError):
        tidy.preview(str(tmp_path))
    assert os.path.exists(tmp_path / "a.png")


def test_bad_token_refused(demo):
    tidy.preview(str(demo))
    with pytest.raises(tidy.TidyError):
        tidy.apply(str(demo), "wrong")


def test_token_single_use(demo):
    p = tidy.preview(str(demo))
    tidy.apply(str(demo), p["token"])
    with pytest.raises(tidy.TidyError):
        tidy.apply(str(demo), p["token"])


def test_undo_with_nothing_to_undo(demo):
    assert tidy.undo(str(demo))["restored"] == 0


def test_demo_folder_is_really_messy(tmp_path):
    import cv2
    d = tidy.make_demo(str(tmp_path / "demo"))
    names = [n for n in os.listdir(d) if not n.startswith(".")]
    assert len(names) >= 35
    buckets = {tidy._bucket(n) for n in names}
    assert buckets == {"Images", "Docs", "Archives", "Code", "Other"}
    pics = [n for n in names if n.endswith((".png", ".jpg"))]
    assert pics and all(cv2.imread(os.path.join(d, n)) is not None for n in pics)   # real thumbnails
    p = tidy.preview(d)
    assert len(p["moves"]) == len(names)


def test_tidy_run_moves_one_file_per_step_and_undo_covers_them(demo):
    run = tidy.TidyRun(str(demo))
    names = [n for n, _ in run.moves]
    assert run.left == 6
    dst = run.step(names[0])
    assert os.path.exists(os.path.join(demo, dst)) and run.left == 5
    run.step(names[1])
    assert tidy.undo(str(demo))["restored"] == 2
    assert os.path.exists(demo / names[0]) and os.path.exists(demo / names[1])


def test_tidy_run_refuses_without_marker(tmp_path):
    (tmp_path / "a.png").write_text("x")
    with pytest.raises(tidy.TidyError):
        tidy.TidyRun(str(tmp_path))


def test_tidy_run_step_unknown_file_is_noop(demo):
    run = tidy.TidyRun(str(demo))
    assert run.step("not-there.txt") is None and run.left == 6


def test_tidy_run_record_logs_an_external_move_for_undo(demo):
    run = tidy.TidyRun(str(demo))
    name, rel = run.moves[0]
    os.makedirs(demo / os.path.dirname(rel), exist_ok=True)
    os.replace(demo / name, demo / rel)                  # Explorer did this move
    run.record(name, rel)
    assert run.left == 5 and tidy.undo(str(demo))["restored"] == 1
    assert os.path.exists(demo / name)
