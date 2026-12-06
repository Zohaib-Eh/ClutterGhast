"""The poltergeist grab: lock on, swoop to your cursor, grab it, drag it, drop it.

Safety: the cursor only moves during the drag phase (<=1.5 s), never clicks,
and the overlay aborts the moment the user moves the mouse against it (user_broke).
"""
import math
import random

LOCK, SWOOP, GRAB, DRAG = 0.3, 0.4, 0.15, 1.0
BREAK_PX = 60


def _ease(t):
    return t * t * (3 - 2 * t)


class DragPlan:
    def __init__(self, cursor, ghost, now, screen, seed=None, tug=False):
        self.rng = random.Random(seed)
        self.screen = screen
        self.tug = tug
        self.ghost0 = ghost
        self.t0 = now
        lock, swoop = (0.15, 0.15) if tug else (LOCK, SWOOP)
        self.t_swoop = now + lock
        self.t_grab = self.t_swoop + swoop
        self.t_drag = self.t_grab + GRAB
        self.drag_s = 0.45 if tug else DRAG
        self.t_end = self.t_drag + self.drag_s
        self.begin_drag(cursor)

    def begin_drag(self, start):
        """Plan the curve from where the cursor actually is when grabbed."""
        x0, y0, x1, y1 = self.screen
        dist = self.rng.uniform(70, 90) if self.tug else self.rng.uniform(320, 580)
        for _ in range(24):
            a = self.rng.uniform(0, 2 * math.pi)
            end = (start[0] + dist * math.cos(a), start[1] + dist * math.sin(a))
            if x0 + 10 <= end[0] <= x1 - 10 and y0 + 10 <= end[1] <= y1 - 10:
                break
        else:
            end = ((x0 + x1) / 2, (y0 + y1) / 2)
        mid = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
        nx, ny = -(end[1] - start[1]), end[0] - start[0]
        bend = self.rng.uniform(-0.45, 0.45)
        self.ctrl = (mid[0] + nx * bend, mid[1] + ny * bend)
        self.start, self.end = start, end

    def _curve(self, t):
        t = _ease(max(0.0, min(1.0, t)))
        (ax, ay), (bx, by), (cx, cy) = self.start, self.ctrl, self.end
        u = 1 - t
        x = u * u * ax + 2 * u * t * bx + t * t * cx
        y = u * u * ay + 2 * u * t * by + t * t * cy
        lo_x, lo_y, hi_x, hi_y = self.screen
        return (min(max(x, lo_x), hi_x - 1), min(max(y, lo_y), hi_y - 1))

    def phase(self, now):
        if now < self.t_swoop:
            return "lock"
        if now < self.t_grab:
            return "swoop"
        if now < self.t_drag:
            return "grab"
        if now < self.t_end:
            return "drag"
        return "done"

    def cursor_target(self, now):
        if self.phase(now) != "drag":
            return None
        return self._curve((now - self.t_drag) / self.drag_s)

    def ghost_pos(self, now, cursor):
        ph = self.phase(now)
        if ph == "lock":
            return self.ghost0
        if ph == "swoop":
            t = _ease((now - self.t_swoop) / (self.t_grab - self.t_swoop))
            return (self.ghost0[0] + (cursor[0] - self.ghost0[0]) * t,
                    self.ghost0[1] + (cursor[1] - self.ghost0[1]) * t)
        if ph == "grab":
            return cursor
        if ph == "drag":   # the ghost leads; the cursor trails its hand
            return self._curve((now - self.t_drag) / self.drag_s + 0.08)
        return cursor


def user_broke(expected, actual):
    return math.hypot(expected[0] - actual[0], expected[1] - actual[1]) > BREAK_PX
