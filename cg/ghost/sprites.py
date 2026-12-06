"""Your ghost's look: Ghost Duel sprite sheets (idle, attack, hit, faint in one row), cached locally."""
import os

import httpx
from PyQt6.QtGui import QImage

from cg import art
from cg.config import DATA, ROOT

CACHE = os.path.join(DATA, "cache")
FRAMES = ("idle", "attack", "hit", "faint")


def load_sheet(path, fw, fh):
    """-> [QImage x4] or None. If the sheet isn't 4 x fw wide, trust the 4-frame layout instead."""
    if not path or not os.path.exists(path):
        return None
    img = QImage(path)
    if img.isNull() or img.width() < 4:
        return None
    if img.width() != 4 * fw:
        fw = img.width() // 4
    fh = img.height()
    return [img.copy(i * fw, 0, fw, fh) for i in range(4)]


def placeholder():
    p = os.path.join(ROOT, "static", "placeholder_sheet.png")
    if not os.path.exists(p):
        art.save_png(p, art.sheet())
    return load_sheet(p, 64, 64)


def _fetch(url, dest):
    if os.path.exists(dest):
        return dest
    try:
        r = httpx.get(url, timeout=8, follow_redirects=True)
        if r.status_code != 200 or not r.content:
            return None
        os.makedirs(CACHE, exist_ok=True)
        with open(dest, "wb") as f:
            f.write(r.content)
        return dest
    except Exception:
        return None


def cache_assets(ghost):
    """-> (sheet_path|None, cry_path|None), keyed by species + stage."""
    key = f"{ghost.get('species', 'x')}_{ghost.get('stage', 1)}".replace("/", "_").replace("\\", "_")
    sheet = cry = None
    if ghost.get("sprite_url"):
        sheet = _fetch(ghost["sprite_url"], os.path.join(CACHE, key + ".png"))
        if sheet and QImage(sheet).isNull():      # got HTML or garbage: drop it, keep placeholder
            os.remove(sheet)
            sheet = None
    if ghost.get("cry_url"):
        ext = os.path.splitext(ghost["cry_url"].split("?")[0])[1] or ".mp3"
        cry = _fetch(ghost["cry_url"], os.path.join(CACHE, key + "_cry" + ext))
    return sheet, cry
