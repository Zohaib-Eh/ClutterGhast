"""Your ghost's local API on :8765. Called by the desk watcher; every call hops onto the Qt thread."""
from fastapi import FastAPI, HTTPException
from PyQt6.QtCore import QObject, pyqtSignal

from cg import tidy

EVENT_TYPES = {"cleansed", "unlocked", "points", "bond_changed", "suspicious", "ok"}


class Bridge(QObject):
    haunt = pyqtSignal(int)
    event = pyqtSignal(dict)
    ghost = pyqtSignal(dict)
    say = pyqtSignal(str)
    hotkey = pyqtSignal(str)


def make_app(bridge, cfg, level_fn):
    app = FastAPI(title="Clutterghast ghost")

    @app.post("/haunt")
    def haunt(body: dict):
        lvl = body.get("level")
        if not isinstance(lvl, int) or not 0 <= lvl <= 5:
            raise HTTPException(400, "level must be 0-5")
        bridge.haunt.emit(lvl)
        return {"ok": True}

    @app.post("/event")
    def event(body: dict):
        if body.get("type") not in EVENT_TYPES:
            raise HTTPException(400, "unknown event type")
        bridge.event.emit(dict(body))
        return {"ok": True}

    @app.post("/ghost")
    def ghost(body: dict):
        bridge.ghost.emit(dict(body))
        return {"ok": True}

    @app.post("/say")
    def say(body: dict):
        """Make your ghost say something (demo script cues, in character)."""
        bridge.say.emit(str(body.get("text", ""))[:200])
        return {"ok": True}

    @app.post("/hotkey")
    def hotkey(body: dict):
        """Press a Clutterghast hotkey from localhost (rehearsals, a phone remote): {"name": "tidy"}."""
        from cg.hotkeys import KEYS
        name = body.get("name")
        if name not in set(KEYS.values()):
            raise HTTPException(400, "unknown hotkey")
        bridge.hotkey.emit(name)
        return {"ok": True}

    @app.post("/tidy")
    def do_tidy(body: dict = None):
        """No token: preview + token. With {"token"}: apply. {"undo": true}: undo."""
        body = body or {}
        if level_fn() > 2:
            bridge.say.emit("Clean your desk first.")
            raise HTTPException(423, "Clean your desk first.")
        try:
            if body.get("undo"):
                r = tidy.undo(cfg.demo_dir)
                bridge.say.emit(f"Put {r['restored']} files back where they were.")
            elif body.get("token"):
                r = tidy.apply(cfg.demo_dir, body["token"])
                bridge.say.emit(f"Tidied {r['moved']} files. Ctrl+Alt+U to undo.")
            else:
                r = tidy.preview(cfg.demo_dir)
                bridge.say.emit(f"I can sort {len(r['moves'])} files into folders. "
                                f"Press Ctrl+Alt+T again to let me.")
        except tidy.TidyError as e:
            bridge.say.emit(str(e))
            raise HTTPException(400, str(e))
        return r

    return app
