"""Clutterghast: one program. Desk watcher + your ghost, one process.

    python clutterghast.py --mock               # no camera, slider/hotkeys drive the mess score
    python clutterghast.py --camera http://192.168.1.20:4747/video
    python clutterghast.py --mock --mock-game   # also run the mock Ghost Duel on :8090
"""
import argparse
import os
import sys
import threading

os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia*=false")
os.environ.setdefault("QT_FFMPEG_DEBUG", "0")
os.environ.setdefault("AV_LOG_FORCE_NOCOLOR", "1")

from cg import config


def parse(argv=None):
    p = argparse.ArgumentParser(prog="clutterghast")
    p.add_argument("--mock", action="store_true", help="no camera; fake mess score")
    p.add_argument("--camera", default=None, help="DroidCam URL or camera index")
    p.add_argument("--mock-game", action="store_true", help="run mock Ghost Duel on :8090")
    p.add_argument("--no-ghost", action="store_true", help="desk watcher only (no overlay)")
    p.add_argument("--no-browser", action="store_true", help="don't open the desk UI")
    p.add_argument("--demo", action="store_true", help="stage timings: away after 10 s idle")
    return p.parse_args(argv)


def on_points_event(state, e):
    """Points engine -> browser UI and your ghost."""
    from cg.notify import post_ghost_bg
    state.broadcast(e)
    text = f"+{e['points']} XP" if e["type"] == "points" else e.get("text", "")
    post_ghost_bg("/event", {"type": e["type"], "text": text}, state.cfg.ghost_port)
    if state.sync:
        state.sync.kick()


def on_unlock(state, souls):
    """A Lost Soul came back with a points response."""
    from cg.notify import post_ghost_bg
    from cg.watcher import soul_of
    for soul in map(soul_of, souls):
        state.broadcast({"type": "unlocked", "soul": soul})
        post_ghost_bg("/event", {"type": "unlocked", "text": soul.get("name", "a Lost Soul"),
                                 "soul": soul}, state.cfg.ghost_port)


def poll_player(state, stop, every=30):
    """Every 30 s: who is your bonded ghost now? (re-bond / evolution shows up here)."""
    from cg import watcher
    while not stop.is_set():
        try:
            watcher.refresh_player(state)
        except Exception:
            pass
        stop.wait(every)


def run_with_ghost(cfg, state, servers, shutdown, open_ui=True):
    """Qt owns the main thread; everything else is a daemon thread. Ctrl+Alt+Q ends it all."""
    import signal
    import httpx
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication
    from cg import watcher, tidy
    from cg.ghost.api import Bridge, make_app as ghost_app
    from cg.ghost.overlay import GhostOverlay
    from cg import hotkeys
    from cg.runtime import Server

    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)                  # only Ctrl+Alt+Q quits (Explorer/Show desktop can close windows)
    app.setApplicationName("Clutterghast")
    app.setQuitOnLastWindowClosed(False)
    ghost = GhostOverlay(cfg)
    ghost.points_since = state.engine.ledger.points_since
    bridge = Bridge()
    bridge.haunt.connect(ghost.on_haunt)
    bridge.event.connect(ghost.on_event)
    bridge.ghost.connect(ghost.on_ghost)
    bridge.say.connect(ghost.cue)                          # /say: demo cues win over random lines
    servers.insert(0, Server(ghost_app(bridge, cfg, lambda: ghost.level), cfg.ghost_port))
    for s in servers:
        s.start()
    servers[0].wait_ready()
    if state.ghost:
        ghost.load_now(state.ghost)          # no swap flash on every launch
    tidy.make_demo(cfg.demo_dir)
    pending = {"token": None, "t": 0}

    def tidy_key(undo=False):
        def work():
            try:
                if undo:
                    httpx.post(f"http://127.0.0.1:{cfg.ghost_port}/tidy", json={"undo": True}, timeout=5)
                    return
                import time as _t
                fresh = pending["token"] and _t.time() - pending["t"] < 110
                body = {"token": pending["token"]} if fresh else {}
                r = httpx.post(f"http://127.0.0.1:{cfg.ghost_port}/tidy", json=body, timeout=5)
                pending["token"] = None if fresh or r.status_code != 200 else r.json().get("token")
                pending["t"] = _t.time()
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    MID = {0: 5, 1: 22, 2: 38, 3: 52, 4: 70, 5: 92}

    def on_key(name):
        if name == "quit":
            ghost.say("Bye for now.")
            QTimer.singleShot(400, app.quit)
        elif name == "tidy":
            ghost.tidy_key()
        elif name == "undo":
            tidy_key(undo=True)
        elif name == "mode":
            ghost.say(f"Switched to {watcher.toggle(state)} mode.")
        elif name == "calm":
            state.calm = not state.calm
            if state.calm and getattr(ghost.plan, "job", None):
                ghost.plan.job.stop = True                 # calm stops an Explorer tidy too
            ghost.say("Calm mode. I'll behave." if state.calm else "Calm mode off. Hehe.")
        elif name == "show":
            ghost.setVisible(not ghost.isVisible())
        elif name == "status":
            ghost.say(f"Mess {round(state.score)}, haunt level {state.level}. "
                      f"{state.engine.ledger.total()} points.", voice=True)
        elif name == "boost":
            watcher.demo_boost(state)
        elif name.startswith("mess") and state.mode == "mock":
            state.mock_score = MID[int(name[4:])]

    bridge.hotkey.connect(on_key)
    hk = hotkeys.start(bridge.hotkey.emit)
    ghost.show()
    name = (state.ghost or {}).get("name")
    ghost.say(f"{name} is watching your desk." if name else "Hello. I'm watching your desk.", voice=True)
    if open_ui:
        from cg.webgame import app_window, close_windows
        close_windows()                                     # no pile-up from earlier launches
        app_window(f"http://127.0.0.1:{cfg.watcher_port}/app")   # one window: Ghost Duel + your desk
    print(f"Desk UI: http://127.0.0.1:{cfg.watcher_port}   Ctrl+Alt+Q to quit")

    signal.signal(signal.SIGINT, lambda *_: app.quit())
    keepalive = QTimer()
    keepalive.timeout.connect(lambda: None)   # lets Python see Ctrl+C
    keepalive.start(200)
    code = app.exec()
    if hk:
        hk.stop()
    shutdown()
    return code


def main(argv=None):
    args = parse(argv)
    cfg = config.load()
    if args.camera:
        cfg.camera = args.camera
    if args.mock:
        cfg.camera = ""
    if args.demo:
        cfg.idle_s = 10.0
    print(f"Clutterghast starting ({'camera ' + cfg.camera if cfg.camera else 'mock'} mode)")

    from cg import watcher
    from cg.runtime import Server

    stop = threading.Event()
    state = watcher.State(cfg)
    from cg.config import DATA
    from cg.points import Ledger, PointsEngine
    import os
    state.engine = PointsEngine(Ledger(os.path.join(DATA, "ledger.db")), lambda e: on_points_event(state, e),
                                snap_dir=watcher.SNAPS)
    from cg import webgame
    game_proc, relink = None, False
    if webgame.should_run(cfg, mock_game=args.mock_game):      # the real Ghost Duel, on this PC
        relink = webgame.configure(cfg)
        try:
            game_proc = webgame.start()
            print(f"Ghost Duel: {cfg.game_url}")
        except (OSError, RuntimeError) as e:
            print(f"Ghost Duel not started ({e}); the desk keeps working and syncs later.")
    from cg.game import GameClient, SyncWorker
    state.client = GameClient(cfg)
    if relink:                                                 # first run / new game: link the demo player
        from cg.game import GameError
        try:
            watcher.link_desk(state, "000000")
            print(f"Linked to Ghost Duel as {state.linked_name}")
        except GameError as e:
            print(f"Auto-link failed ({e}); use Link your desk in the UI.")
    state.sync = SyncWorker(state.engine.ledger, state.client, state,
                            on_unlock=lambda souls: on_unlock(state, souls),
                            on_ghost=lambda g: watcher.set_ghost(state, g))
    state.sync.start()
    threading.Thread(target=poll_player, args=(state, stop), daemon=True, name="player").start()

    servers = [Server(watcher.make_app(state), cfg.watcher_port)]
    if args.mock_game:
        import mock_game_server
        servers.append(Server(mock_game_server.app, 8090))
    threading.Thread(target=watcher.run_loop, args=(state, stop), daemon=True, name="desk").start()
    def shutdown():
        stop.set()
        webgame.close_windows()                            # take our desk + game windows with us
        if game_proc:
            game_proc.terminate()
        for s in servers:
            s.stop()

    if args.no_ghost:
        for s in servers:
            s.start()
        print(f"Desk UI: http://127.0.0.1:{cfg.watcher_port}  (Ctrl+C to quit)")
        try:
            while not stop.wait(0.5):
                pass
        except KeyboardInterrupt:
            pass
        shutdown()
        return 0
    return run_with_ghost(cfg, state, servers, shutdown, open_ui=not args.no_browser)


if __name__ == "__main__":
    sys.exit(main())
