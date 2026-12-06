"""Mess score (0-100) -> haunt level (0-5), smoothed so the stage doesn't flicker."""
from collections import deque
from statistics import median


def score_to_level(score, bands):
    """bands = upper bounds of levels 0..4; anything above the last is level 5."""
    for lvl, top in enumerate(bands):
        if score <= top:
            return lvl
    return len(bands)


class LevelTracker:
    def __init__(self, bands, dwell=2.0, window=5):
        self.bands = bands
        self.dwell = dwell
        self.scores = deque(maxlen=window)
        self.level = None
        self.pending = None   # (level, since)

    def update(self, score, now):
        self.scores.append(score)
        cand = score_to_level(median(self.scores), self.bands)
        if self.level is None:
            self.level = cand
        elif cand == self.level:
            self.pending = None
        elif self.pending is None or self.pending[0] != cand:
            self.pending = (cand, now)
        elif now - self.pending[1] >= self.dwell:
            self.level, self.pending = cand, None
        return self.level
