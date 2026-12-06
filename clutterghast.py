"""Clutterghast: one program. Desk watcher + your ghost, one process.

    python clutterghast.py --mock               # no camera, slider/hotkeys drive the mess score
    python clutterghast.py --camera http://192.168.1.20:4747/video
    python clutterghast.py --mock --mock-game   # also run the mock Ghost Duel on :8090
"""
import argparse
import sys

from cg import config


def parse(argv=None):
    p = argparse.ArgumentParser(prog="clutterghast")
    p.add_argument("--mock", action="store_true", help="no camera; fake mess score")
    p.add_argument("--camera", default=None, help="DroidCam URL or camera index")
    p.add_argument("--mock-game", action="store_true", help="run mock Ghost Duel on :8090")
    p.add_argument("--no-ghost", action="store_true", help="desk watcher only (no overlay)")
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
    for soul in souls:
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


def main(argv=None):
    args = parse(argv)
    cfg = config.load()
    if args.camera:
        cfg.camera = args.camera
    if args.mock:
        cfg.camera = ""
    print(f"Clutterghast starting ({'camera ' + cfg.camera if cfg.camera else 'mock'} mode)")

    import threading
    from cg import watcher
    from cg.runtime import Server

    stop = threading.Event()
    state = watcher.State(cfg)
    from cg.config import DATA
    from cg.points import Ledger, PointsEngine
    import os
    state.engine = PointsEngine(Ledger(os.path.join(DATA, "ledger.db")), lambda e: on_points_event(state, e),
                                snap_dir=watcher.SNAPS)
    from cg.game import GameClient, SyncWorker
    state.client = GameClient(cfg)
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
    for s in servers:
        s.start()
    print(f"Desk UI: http://127.0.0.1:{cfg.watcher_port}")

    def shutdown():
        stop.set()
        for s in servers:
            s.stop()

    try:
        while not stop.wait(0.5):
            pass
    except KeyboardInterrupt:
        pass
    shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
