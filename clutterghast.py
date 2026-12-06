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
    servers = [Server(watcher.make_app(state), cfg.watcher_port)]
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
