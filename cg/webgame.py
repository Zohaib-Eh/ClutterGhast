"""Run the real Ghost Duel (web-app/clutterghast-web, Node) next to the desk, on this PC."""
import os
import socket
import subprocess
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web-app", "clutterghast-web")
PORT = 8787
LOCAL = ("127.0.0.1", "localhost")


def desk_secret(web=WEB):
    try:
        with open(os.path.join(web, ".env"), encoding="utf-8") as f:
            for line in f:
                k, _, v = line.strip().partition("=")
                if k == "CLUTTERGHAST_DESK_SECRET":
                    return v.strip().strip("'\"")
    except OSError:
        return "dev-secret-change-me"        # the game server's own default when it has no .env
    return ""


def should_run(cfg, web=WEB, mock_game=False):
    """Use the bundled game unless you asked for the mock or set a different GAME_URL yourself."""
    if mock_game or not os.path.isfile(os.path.join(web, "server", "index.js")):
        return False
    chosen = "game_url" in cfg.set_keys or os.environ.get("GAME_URL")
    return not chosen or any(h in cfg.game_url for h in LOCAL)


def configure(cfg, web=WEB, port=PORT):
    """Point the desk at the local game. -> True if the desk must (re)link there."""
    cfg.game_url = f"http://127.0.0.1:{port}"
    cfg.hd_secret = os.environ.get("HD_SECRET") or desk_secret(web) or cfg.hd_secret
    return not cfg.player_id or cfg.linked_game != cfg.game_url


def _up(port):
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def start(web=WEB, port=PORT, wait=20):
    """Start `node server/index.js` (or reuse one already on the port). -> Popen, or None if reused."""
    if _up(port):
        return None
    env = dict(os.environ, PORT=str(port), PUBLIC_BASE_URL=f"http://127.0.0.1:{port}")   # not the .env tunnel
    log = open(os.path.join(ROOT, "data", "ghost-duel.log"), "a", encoding="utf-8")
    proc = subprocess.Popen(["node", os.path.join("server", "index.js")], cwd=web, env=env,
                            stdout=log, stderr=subprocess.STDOUT,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    t = time.time()
    while time.time() - t < wait and proc.poll() is None:
        if _up(port):
            return proc
        time.sleep(0.2)
    raise RuntimeError("Ghost Duel did not start: see data/ghost-duel.log")


BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe"]


def app_window(url, size="1360,880"):
    """Open a page as its own app window (Edge/Chrome --app), like a desktop app. Falls back to a tab."""
    exe = next((b for b in BROWSERS if os.path.exists(b)), None)
    if exe:
        subprocess.Popen([exe, f"--app={url}", f"--window-size={size}"])
    else:
        import webbrowser
        webbrowser.open(url)


TITLES = ("Clutterghast", "Clutterghast: Ghost Duel")     # our --app windows show the bare page title


def close_windows(titles=TITLES):
    """Close Clutterghast's own app windows (left from a previous launch). Browser tabs keep their
    ' - Google Chrome' suffix, so only --app windows match. -> how many were closed."""
    if os.name != "nt":
        return 0
    import ctypes
    from ctypes import wintypes
    u, hits = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def each(h, _):
        t, c = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(64)
        u.GetWindowTextW(h, t, 256)
        u.GetClassNameW(h, c, 64)
        if u.IsWindowVisible(h) and c.value == "Chrome_WidgetWin_1" and t.value in titles:
            hits.append(h)
        return True
    u.EnumWindows(each, 0)
    for h in hits:
        u.PostMessageW(h, 0x0010, 0, 0)                     # WM_CLOSE
    return len(hits)
