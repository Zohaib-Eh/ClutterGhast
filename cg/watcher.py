"""Desk watcher: mess score -> haunt level -> points, served to the browser UI over /ws."""
import asyncio
import json
import html
import os
import random
import threading
import time

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from cg.config import ROOT, DATA
from cg.levels import LevelTracker
from cg.notify import post_ghost_bg

STATIC = os.path.join(ROOT, "static")
SNAPS = os.path.join(DATA, "snapshots")
GHOST_FILE = os.path.join(DATA, "ghost.json")   # last bonded ghost, so startup shows it straight away
HAUNT_REPOST_S = 5.0       # re-tell your ghost its level, in case it missed a change


class State:
    def __init__(self, cfg):
        self.cfg = cfg
        self.mode = "camera" if cfg.camera else "mock"
        self.mock_score = 10.0
        self.score = 0.0
        self.smoothed = False      # first camera reading is taken as is
        self.level = 0
        self.valid = True
        self.reason = "ok"
        self.ghost = None          # bonded ghost dict from Ghost Duel
        if cfg.player_id and os.path.exists(GHOST_FILE):
            try:
                with open(GHOST_FILE, encoding="utf-8") as f:
                    self.ghost = json.load(f)
            except (OSError, ValueError):
                pass
        self.linked_name = ""
        self.error = ""
        self.calm = False
        self.engine = None         # PointsEngine (task 4)
        self.sync = None           # SyncWorker (task 5)
        self.client = None         # GameClient (task 5)
        self.camera = None
        self.frame = None          # latest camera frame (BGR)
        self.ref = None            # calibration frame
        self.loop = None           # server asyncio loop
        self.queues = set()
        self.lock = threading.Lock()

    # --- push to browser -------------------------------------------------
    def broadcast(self, event):
        if not self.loop:
            return
        with self.lock:
            qs = list(self.queues)
        for q in qs:
            self.loop.call_soon_threadsafe(q.put_nowait, event)

    def snapshot(self):
        eng = self.engine
        return {
            "score": round(self.score, 1), "level": self.level, "valid": self.valid,
            "brightness": getattr(self, "brightness", None),
            "seen": getattr(self, "llm_items", None), "llm_error": getattr(self, "llm_error", None),
            "reason": self.reason, "mode": self.mode, "calm": self.calm,
            "total": eng.ledger.total() if eng else 0,
            "recent": eng.ledger.recent(10) if eng else [],
            "focus": bool(eng and eng.focus_since),
            "ghost": self.ghost, "linked": self.linked_name, "error": self.error,
            "calibrated": self.ref is not None,
            "duel_url": self.duel_url(),
        }

    def duel_url(self):
        c = self.cfg
        if not c.player_id:
            return ""
        return f"{c.game_url}/?player={c.player_id}&t={c.login_token}"

    # --- one tick of the desk loop -------------------------------------
    def read_score(self):
        """-> (score, valid, reason, frame). Mock never touches OpenCV."""
        if self.mode == "mock":
            return max(0.0, min(100.0, self.mock_score + random.uniform(-2, 2))), True, "ok", None
        from cg import vision, anticheat
        if self.camera is None:
            self.camera = vision.Camera(self.cfg.camera)
        frame = self.camera.read()
        if frame is None:
            return self.score, False, "camera offline", None
        self.brightness = round(float(frame.mean()), 1)   # shown in the UI state: tune dark_thresh by it
        ok, reason = anticheat.check_frame(frame, self.ref, self.cfg)
        if not ok:
            return self.score, False, reason, frame
        from cg import llm_vision
        if getattr(self, "llm", None) is None and llm_vision.available():
            self.llm = llm_vision.Scorer()                 # Claude vision when a key is set
        if getattr(self, "llm", None):
            self.llm.feed(frame)
            score = self.llm.score
            self.llm_items, self.llm_error = self.llm.items, self.llm.error
        else:
            score = vision.mess_score(frame)
        if score is None:
            return self.score, False, "warming up", frame
        # ponytail: change_score (vs calibration) is off: too fragile when the phone or lighting shifts
        if self.smoothed:                                  # YOLO flickers frame to frame: average ~5 s
            score = self.score + (score - self.score) * SMOOTH
        self.smoothed = True
        return score, True, "ok", frame


def run_loop(state, stop, period=0.5):
    tracker = LevelTracker(state.cfg.level_bands)
    last_level, last_post = None, 0.0
    was_suspicious = False
    while not stop.is_set():
        now = time.time()
        try:
            score, valid, reason, frame = state.read_score()
        except Exception as e:  # never let the camera kill the program
            score, valid, reason, frame = state.score, False, f"camera error: {e}", None
        state.valid, state.reason = valid, reason
        if frame is not None:
            state.frame = frame
        if valid:
            state.score = score
            state.level = tracker.update(score, now)
        suspicious = reason in ("too dark", "too uniform", "not your desk")   # not Wi-Fi hiccups
        if suspicious != was_suspicious:
            post_ghost_bg("/event", {"type": "suspicious" if suspicious else "ok", "text": reason},
                          state.cfg.ghost_port)
            was_suspicious = suspicious
        level = 0 if state.calm else state.level
        if level != last_level or now - last_post >= HAUNT_REPOST_S:
            post_ghost_bg("/haunt", {"level": level}, state.cfg.ghost_port)
            last_level, last_post = level, now
        if state.engine:
            try:
                state.engine.tick(now, state.score, state.level, valid, state.frame)
            except Exception as e:
                state.error = f"points error: {e}"
        stop.wait(period)


def make_app(state):
    app = FastAPI(title="Clutterghast")

    @app.on_event("startup")
    async def _grab_loop():
        state.loop = asyncio.get_running_loop()

    @app.get("/")
    def index():
        return FileResponse(os.path.join(STATIC, "index.html"))

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        state.loop = asyncio.get_running_loop()
        q = asyncio.Queue()
        state.queues.add(q)
        try:
            while True:
                await sock.send_text(json.dumps({"state": state.snapshot()}))
                try:
                    while True:
                        ev = await asyncio.wait_for(q.get(), timeout=0.5)
                        await sock.send_text(json.dumps({"event": ev}))
                except asyncio.TimeoutError:
                    pass
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            state.queues.discard(q)

    @app.post("/api/mock_score")
    def mock_score(body: dict):
        state.mock_score = float(body.get("score", 0))
        return {"ok": True}

    @app.post("/api/toggle_mode")
    def toggle_mode():
        return {"ok": True, "mode": toggle(state)}

    @app.post("/api/calm")
    def calm():
        state.calm = not state.calm
        return {"ok": True, "calm": state.calm}

    @app.post("/api/calibrate")
    def calibrate():
        if state.frame is None:
            raise HTTPException(400, "No camera frame yet. Start camera mode first.")
        state.ref = state.frame.copy()
        os.makedirs(DATA, exist_ok=True)
        import cv2
        cv2.imwrite(os.path.join(DATA, "reference.jpg"), state.ref)
        return {"ok": True}

    @app.post("/api/focus")
    def focus(body: dict):
        if not state.engine:
            raise HTTPException(503, "points not ready")
        state.engine.set_focus(bool(body.get("on")), time.time())
        return {"ok": True}

    @app.post("/api/boost")
    def boost():
        return {"ok": demo_boost(state)}

    @app.post("/api/link")
    def link(body: dict):
        if not state.client:
            raise HTTPException(503, "sync not ready")
        from cg.game import GameError
        try:
            res = link_desk(state, str(body.get("code", "")).strip())
        except GameError as e:
            msg = {404: "That code is invalid or expired.", 401: "Desk secret rejected."}.get(
                e.status, "Could not reach Ghost Duel.")
            raise HTTPException(e.status if e.status in (401, 404) else 502, msg)
        return {"ok": True, "name": res.get("name", "")}

    @app.get("/api/frame.jpg")
    def frame_jpg():
        """What the camera sees right now (for tuning on site)."""
        import cv2
        from fastapi import Response
        if state.frame is None:
            raise HTTPException(404, "no camera frame")
        return Response(cv2.imencode(".jpg", state.frame)[1].tobytes(), media_type="image/jpeg")

    @app.get("/app", response_class=HTMLResponse)
    def one_app():
        """Clutterghast + Ghost Duel in one window: tabs over two frames."""
        with open(os.path.join(STATIC, "app.html"), encoding="utf-8") as f:
            return f.read().replace("__DUEL__", html.escape(state.duel_url() or state.cfg.game_url, quote=True))

    @app.post("/api/open_duel")
    def open_duel():
        url = state.duel_url() or state.cfg.game_url
        from cg.webgame import app_window
        app_window(url)
        return {"ok": True, "url": url}

    @app.get("/snapshots/{name}")
    def snap(name: str):
        p = os.path.join(SNAPS, os.path.basename(name))
        if not os.path.exists(p):
            raise HTTPException(404)
        return FileResponse(p)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def toggle(state):
    state.mode = "mock" if state.mode == "camera" else "camera"
    if state.mode == "mock" and state.camera is not None:
        state.camera.stop()
        state.camera = None
    if state.mode == "camera" and not state.cfg.camera:
        state.cfg.camera = "0"
    return state.mode


def demo_boost(state):
    if state.engine:
        state.engine.force_cleanse(time.time(), state.frame)
        return True
    return False


def link_desk(state, code):
    """Pair this desk with a Ghost Duel player (raises cg.game.GameError)."""
    res = state.client.link(code)
    c = state.cfg
    c.player_id, c.login_token, c.linked_game = res["player_id"], res["login_token"], c.game_url
    state.linked_name = res.get("name", "")
    state.error = ""
    if c.path:
        c.save()
    if res.get("bonded_ghost"):
        set_ghost(state, res["bonded_ghost"])     # Ghost Duel sends it with the link: show it now
    refresh_player(state)
    return res


SMOOTH = 0.1     # per 0.5 s tick: a real change shows in a few seconds, a one-frame miss doesn't


def soul_of(u):
    """Ghost Duel 'unlocked' entries: Lost Soul objects, or milestone ids like 'first_cleanse'."""
    if isinstance(u, dict):
        return u
    return {"name": str(u).replace("_", " ").title()}


def refresh_player(state):
    """Pull the bonded ghost from Ghost Duel; tell your ghost if it changed."""
    if not (state.client and state.cfg.player_id):
        return
    p = state.client.get_player()
    if not p:
        return
    state.linked_name = p.get("name", state.linked_name)
    set_ghost(state, p.get("bonded_ghost"))


def set_ghost(state, g):
    if not g:
        return
    old = state.ghost
    state.ghost = g
    try:
        os.makedirs(os.path.dirname(GHOST_FILE), exist_ok=True)
        with open(GHOST_FILE, "w", encoding="utf-8") as f:
            json.dump(g, f)
    except OSError:
        pass
    post_ghost_bg("/ghost", g, state.cfg.ghost_port)
    if old and any(old.get(k) != g.get(k) for k in ("id", "species", "stage")):
        post_ghost_bg("/event", {"type": "bond_changed", "text": g.get("name", "")}, state.cfg.ghost_port)
        state.broadcast({"type": "bond_changed", "ghost": g})
