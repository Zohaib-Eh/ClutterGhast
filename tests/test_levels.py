from cg.levels import score_to_level, LevelTracker

BANDS = [15, 30, 45, 60, 80]

def test_score_to_level_bands():
    assert score_to_level(0, BANDS) == 0
    assert score_to_level(15, BANDS) == 0
    assert score_to_level(16, BANDS) == 1
    assert score_to_level(50, BANDS) == 3
    assert score_to_level(81, BANDS) == 5
    assert score_to_level(100, BANDS) == 5

def test_single_spike_ignored():
    t = LevelTracker(BANDS, dwell=2.0)
    for i in range(5):
        t.update(10, i * 0.5)
    assert t.update(90, 2.5) == 0

def test_sustained_change_applies_after_dwell():
    t = LevelTracker(BANDS, dwell=2.0)
    for i in range(5):
        t.update(10, i * 0.1)
    now = 1.0
    lvl = 0
    while now < 3.6:  # median flips at ~1.2s, then 2s dwell
        lvl = t.update(90, now)
        now += 0.1
    assert lvl == 5

def test_not_applied_before_dwell():
    t = LevelTracker(BANDS, dwell=2.0)
    t.update(10, 0)
    for i in range(10):
        lvl = t.update(90, 1 + i * 0.1)
    assert lvl == 0
