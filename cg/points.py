"""Points engine + local SQLite ledger. Every award is a ledger row with a kind and a uuid4."""
import datetime as dt
import os
import sqlite3
import threading
import time
import uuid
from collections import deque

CLEAN_LEVEL_MAX = 1
CLEANSE_DROP = 30
CLEANSE_WINDOW = 60
CLEANSE_POINTS = 50
CLEANSE_COOLDOWN = 300
STREAK_POINTS = 25
STREAK_MAX = 5


class Ledger:
    def __init__(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock, self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS ledger(
                event_id TEXT PRIMARY KEY, ts REAL, points INTEGER, reason TEXT,
                kind TEXT, synced INTEGER DEFAULT 0)""")
            self.db.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")

    def add(self, points, reason, kind, ts=None):
        row = {"event_id": str(uuid.uuid4()), "ts": ts or time.time(), "points": int(points),
               "reason": reason, "kind": kind, "synced": 0}
        with self.lock, self.db:
            self.db.execute("INSERT INTO ledger VALUES(:event_id,:ts,:points,:reason,:kind,:synced)", row)
        return row

    def _rows(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def unsynced(self, kind=None):
        if kind:
            return self._rows("SELECT * FROM ledger WHERE synced=0 AND kind=? ORDER BY ts", (kind,))
        return self._rows("SELECT * FROM ledger WHERE synced=0 ORDER BY ts")

    def mark_synced(self, ids):
        with self.lock, self.db:
            self.db.executemany("UPDATE ledger SET synced=1 WHERE event_id=?", [(i,) for i in ids])

    def total(self):
        with self.lock:
            return self.db.execute("SELECT COALESCE(SUM(points),0) FROM ledger").fetchone()[0]

    def points_since(self, ts):
        with self.lock:
            return self.db.execute("SELECT COALESCE(SUM(points),0) FROM ledger WHERE ts>=?", (ts,)).fetchone()[0]

    def recent(self, n=10):
        return self._rows("SELECT * FROM ledger ORDER BY ts DESC, rowid DESC LIMIT ?", (n,))

    def meta_get(self, k, default=None):
        with self.lock:
            r = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r[0] if r else default

    def meta_set(self, k, v):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, str(v)))


class PointsEngine:
    def __init__(self, ledger, on_event=lambda e: None, snap_dir=None):
        self.ledger = ledger
        self.on_event = on_event
        self.snap_dir = snap_dir
        self.clean_since = None
        self.focus_since = None
        self.focus_mark = None
        self.history = deque()          # (t, score) for the last CLEANSE_WINDOW seconds
        self.before = None              # (t, score, frame) of the messiest recent moment
        self.last_cleanse = -1e18
        self.lock = threading.RLock()     # desk loop, hotkeys and the web UI all call in

    def _award(self, points, reason, kind, ts):
        row = self.ledger.add(points, reason, kind, ts)
        self.on_event({"type": "points", "points": points, "kind": kind, "text": reason,
                       "event_id": row["event_id"]})
        return row

    # ------------------------------------------------------------------
    def tick(self, now, score, level, valid, frame=None):
        with self.lock:
            self._tick(now, score, level, valid, frame)

    def _tick(self, now, score, level, valid, frame):
        self._focus(now)
        if not valid:
            self.clean_since = None
            return
        # clean minutes (+ the day's streak bonus on the first one)
        if level <= CLEAN_LEVEL_MAX:
            if self.clean_since is None:
                self.clean_since = now
            elif now - self.clean_since >= 60:
                self.clean_since += 60
                self._award(1, "you kept your desk clean for a minute", "clean_minutes", now)
                self._streak(now)
        else:
            self.clean_since = None
        # cleanse: messiest score in the last 60 s minus now >= 30
        self.history.append((now, score))
        while self.history and now - self.history[0][0] > CLEANSE_WINDOW:
            self.history.popleft()
        peak = max(s for _, s in self.history)
        b = self.before
        if b is None or score >= b[1] or now - b[0] > CLEANSE_WINDOW:
            self.before = (now, score, frame)
        if peak - score >= CLEANSE_DROP and now - self.last_cleanse >= CLEANSE_COOLDOWN:
            self._cleanse(now, frame, peak - score)

    def _streak(self, now):
        today = dt.date.fromtimestamp(now)
        last = self.ledger.meta_get("streak_date")
        if last == today.isoformat():
            return
        day = int(self.ledger.meta_get("streak_day", "0"))
        day = day + 1 if last == (today - dt.timedelta(days=1)).isoformat() else 1
        self.ledger.meta_set("streak_date", today.isoformat())
        self.ledger.meta_set("streak_day", day)
        pts = STREAK_POINTS * min(day, STREAK_MAX)
        self._award(pts, f"you're on a {day}-day clean streak" if day > 1
                    else "your first clean minute today started a streak", "streak", now)

    def _cleanse(self, now, frame, drop):
        self.last_cleanse = now
        row = self._award(CLEANSE_POINTS, "you cleansed your desk", "cleanse", now)
        before, after = self._snap(row["event_id"], self.before[2] if self.before else None, frame)
        self.on_event({"type": "cleansed", "points": CLEANSE_POINTS, "drop": round(drop),
                       "before": before, "after": after,
                       "text": f"You cleaned your desk: mess down {round(drop)}. +{CLEANSE_POINTS} points."})
        self.history.clear()
        self.before = None

    def _snap(self, eid, before, after):
        if not self.snap_dir:
            return None, None
        names = []
        for tag, img in (("before", before), ("after", after)):
            if img is None:
                names.append(None)
                continue
            import cv2
            os.makedirs(self.snap_dir, exist_ok=True)
            name = f"{eid}_{tag}.jpg"
            cv2.imwrite(os.path.join(self.snap_dir, name), img)
            names.append(name)
        return tuple(names)

    def _focus(self, now):
        while self.focus_since is not None and now - self.focus_mark >= 60:
            self.focus_mark += 60
            self._award(1, "you stayed focused for a minute", "focus", self.focus_mark)

    # ------------------------------------------------------------------
    def set_focus(self, on, now):
        with self.lock:
            self._set_focus(on, now)

    def _set_focus(self, on, now):
        if on and self.focus_since is None:
            self.focus_since = self.focus_mark = now
        elif not on:
            self._focus(now)
            self.focus_since = self.focus_mark = None

    def force_cleanse(self, now, frame=None):
        """Demo boost: a real cleanse in the ledger, ignoring the cooldown."""
        with self.lock:
            self._cleanse(now, frame, CLEANSE_DROP)
