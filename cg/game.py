"""Talking to Ghost Duel: linking, the player's bonded ghost, and the points sync worker."""
import datetime as dt
import threading
import time
import uuid

import httpx

BATCHED = ("clean_minutes", "focus")
BATCH_AGE = 300
BATCH_REASON = {"clean_minutes": "you kept your desk clean for {n} minutes",
                "focus": "you stayed focused for {n} minutes"}


class GameError(Exception):
    def __init__(self, status, msg=""):
        super().__init__(msg or f"Ghost Duel returned {status}")
        self.status = status


class GameClient:
    def __init__(self, cfg, http=None):
        self.cfg = cfg
        self.http = http or httpx.Client(timeout=5)

    def _h(self):
        return {"x-hd-secret": self.cfg.hd_secret}

    def link(self, code):
        try:
            r = self.http.post(f"{self.cfg.game_url}/api/link", json={"code": code}, headers=self._h())
        except httpx.HTTPError as e:
            raise GameError(0, str(e))
        if r.status_code != 200:
            raise GameError(r.status_code)
        return r.json()

    def post_points(self, ev):
        body = {"player_id": self.cfg.player_id or ev.get("player_id"), "points": ev["points"],
                "reason": ev["reason"], "source": "clutterghast", "event_id": ev["event_id"], "kind": ev["kind"]}
        if ev.get("streak_days"):
            body["streak_days"] = int(ev["streak_days"])
        r = self.http.post(f"{self.cfg.game_url}/api/points", json=body, headers=self._h())
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, {}

    def get_player(self):
        if not self.cfg.player_id:
            return None
        try:
            r = self.http.get(f"{self.cfg.game_url}/api/player/{self.cfg.player_id}", headers=self._h())
            return r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return None


def _midnight_after(now):
    d = dt.date.fromtimestamp(now) + dt.timedelta(days=1)
    return dt.datetime.combine(d, dt.time()).timestamp()


class SyncWorker:
    def __init__(self, ledger, client, state, on_unlock=lambda souls: None, on_ghost=lambda g: None):
        self.ledger, self.client, self.state = ledger, client, state
        self.on_unlock, self.on_ghost = on_unlock, on_ghost
        self.paused_until = 0.0     # 429: daily cap
        self.retry_at = 0.0         # offline backoff
        self.failures = 0
        self.wake = threading.Event()

    def batches(self, now):
        """-> [(ids, event)]: cleanse/streak one by one; clean_minutes/focus merged per kind once 5 min old."""
        out = []
        rows = self.ledger.unsynced()
        for r in rows:
            if r["kind"] not in BATCHED:
                if r["kind"] == "streak":
                    r = {**r, "streak_days": int(self.ledger.meta_get("streak_day", "1"))}
                out.append(([r["event_id"]], r))
        for kind in BATCHED:
            group = [r for r in rows if r["kind"] == kind]
            if group and now - group[0]["ts"] >= BATCH_AGE:
                ids = [r["event_id"] for r in group]
                n = sum(r["points"] for r in group)
                out.append((ids, {"event_id": str(uuid.uuid5(uuid.NAMESPACE_URL, ",".join(ids))),
                                  "points": n, "kind": kind, "reason": BATCH_REASON[kind].format(n=n)}))
        return out

    def run_once(self, now):
        if not self.state.cfg.player_id or now < self.paused_until or now < self.retry_at:
            return
        for ids, ev in self.batches(now):
            try:
                status, body = self.client.post_points(ev)
            except httpx.HTTPError:
                self.failures += 1
                self.retry_at = now + min(60, 2 ** self.failures)
                return
            self.failures = 0
            if status == 200:
                self.ledger.mark_synced(ids)
                self.state.error = ""
                if body.get("bonded_ghost"):
                    self.on_ghost(body["bonded_ghost"])
                if body.get("unlocked"):
                    self.on_unlock(body["unlocked"])
            elif status == 429:
                self.paused_until = _midnight_after(now)
                self.state.error = "You hit today's point cap on Ghost Duel. Points still count here and sync tomorrow."
                return
            elif status == 401:
                self.state.error = "Ghost Duel rejected this desk's secret. Check HD_SECRET in config.json."
                return
            elif status == 404:
                self.state.error = "Your player was not found on Ghost Duel. Link your desk again."
                return
            else:
                self.state.error = f"Ghost Duel refused a points event ({status})."

    def kick(self):
        self.wake.set()

    def start(self):
        def loop():
            while True:
                try:
                    self.run_once(time.time())
                except Exception as e:
                    self.state.error = f"sync error: {e}"
                self.wake.wait(2)
                self.wake.clear()
        threading.Thread(target=loop, daemon=True, name="sync").start()
