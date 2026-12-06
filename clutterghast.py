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


def main(argv=None):
    args = parse(argv)
    cfg = config.load()
    if args.camera:
        cfg.camera = args.camera
    if args.mock:
        cfg.camera = ""
    print(f"Clutterghast starting ({'camera ' + cfg.camera if cfg.camera else 'mock'} mode)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
