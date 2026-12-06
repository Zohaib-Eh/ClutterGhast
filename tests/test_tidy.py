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
