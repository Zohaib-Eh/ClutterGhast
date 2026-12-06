"""When does your ghost leave home, and what for?

decide(): home / good_visit (tidy desk, you're away) / haunt (messy desk, you're working).
HeartPlan: the good visit: fly to the cursor, take it, trace a heart, let go.
"""
import ctypes
import math
import sys
import time

ACTIVE_S = 5.0        # input within 5 s = you're working
FLY, TAKE, TRACE = 0.8, 0.25, 2.5


def idle_seconds():
    """Seconds since your last real mouse/keyboard input (the ghost's own cursor moves don't count)."""
    if sys.platform == "win32":
        class LII(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        lii = LII()
        lii.cbSize = ctypes.sizeof(lii)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return ((ctypes.windll.kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000.0
    return 0.0        # elsewhere: always "working" (no away visits)


def decide(level, idle, idle_s, away_done):
    if level <= 2:
        return "good_visit" if idle >= idle_s and not away_done else "home"
    if level >= 4 and idle < ACTIVE_S:
        return "haunt"
    return "home"


def _heart(t):
    return (16 * math.sin(t) ** 3,
            -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)))


class HeartPlan:
    tug = False

    def __init__(self, cursor, ghost, now, screen, scale=4.5):
        self.ghost0, self.screen, self.scale = ghost, screen, scale
        self.t0 = now
        self.t_take = now + FLY
        self.t_trace = self.t_take + TAKE
        self.trace_s = TRACE
        self.t_end = self.t_trace + TRACE
        self.begin_trace(cursor)

    def begin_trace(self, start):
        self.start = start

    def phase(self, now):
        if now < self.t_take:
            return "fly"
        if now < self.t_trace:
            return "take"
        if now < self.t_end:
            return "trace"
        return "done"

    def cursor_target(self, now):
        if self.phase(now) != "trace":
            return None
        t = (now - self.t_trace) / self.trace_s * 2 * math.pi
        hx, hy = _heart(t)
        ox, oy = _heart(0)
        x = self.start[0] + (hx - ox) * self.scale
        y = self.start[1] + (hy - oy) * self.scale
        x0, y0, x1, y1 = self.screen
        return (min(max(x, x0), x1 - 1), min(max(y, y0), y1 - 1))

    def ghost_pos(self, now, cursor):
        if self.phase(now) == "fly":
            t = (now - self.t0) / FLY
            t = t * t * (3 - 2 * t)
            return (self.ghost0[0] + (cursor[0] - self.ghost0[0]) * t,
                    self.ghost0[1] + (cursor[1] - self.ghost0[1]) * t)
        return cursor
