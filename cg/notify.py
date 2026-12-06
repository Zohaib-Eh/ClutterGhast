"""Desk watcher -> your ghost, over the local API. Never raises: the ghost may not be up."""
import threading

import httpx


def post_ghost(path, body, port=8765):
    try:
        httpx.post(f"http://127.0.0.1:{port}{path}", json=body, timeout=0.5)
    except Exception:
        pass


def post_ghost_bg(path, body, port=8765):
    threading.Thread(target=post_ghost, args=(path, body, port), daemon=True).start()
