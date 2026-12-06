"""Choreography for the tidy board: cursor to each file, pick it up, carry it to its folder, drop it."""
import math


def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


class BoardPlan:
    INTRO = 0.7       # board fades in; cursor floats to the first file
    PICK = 0.3        # fraction of each step spent reaching the file
    OUTRO = 2.2       # "All tidy" before the board fades
    tug = False

    def __init__(self, items, cursor, now, per=0.45):
        """items: [(name, file_xy, folder_xy)] in global screen coordinates."""
        self.items, self.per = list(items), per
        self.start = cursor
        self.t0 = now
        self.t_items = now + self.INTRO
        self.t_end = self.t_items + len(self.items) * per
        self.dropped = 0

    def phase(self, now):
        if now < self.t_items:
            return "intro"
        if now < self.t_end:
            return "carry"
        if now < self.t_end + self.OUTRO:
            return "outro"
        return "done"

    def _step(self, now):
        k = int((now - self.t_items) / self.per)
        return k, (now - self.t_items - k * self.per) / self.per

    def cursor_target(self, now):
        ph = self.phase(now)
        if ph == "intro":
            if not self.items:
                return None
            return self._lerp(self.start, self.items[0][1], _ease((now - self.t0) / self.INTRO))
        if ph != "carry":
            return None
        k, u = self._step(now)
        name, file_xy, folder_xy = self.items[k]
        if u < self.PICK:                               # from the last drop to this file
            prev = self.items[k - 1][2] if k else file_xy
            return self._lerp(prev, file_xy, _ease(u / self.PICK))
        v = _ease((u - self.PICK) / (1 - self.PICK))    # carry along a little arc
        x, y = self._lerp(file_xy, folder_xy, v)
        return (x, y - math.sin(v * math.pi) * 60)

    def holding(self, now):
        if self.phase(now) != "carry":
            return None
        k, u = self._step(now)
        return self.items[k][0] if u >= self.PICK else None

    def poll(self, now):
        """Names dropped since the last poll (each exactly once, in order)."""
        if now < self.t_items:
            return []
        n = min(len(self.items), int((now - self.t_items) / self.per))
        out = [it[0] for it in self.items[self.dropped:n]]
        self.dropped = n
        return out

    def ghost_pos(self, now, cursor):
        return cursor

    @staticmethod
    def _lerp(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
