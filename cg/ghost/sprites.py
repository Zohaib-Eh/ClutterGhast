"""Your ghost's look: Ghost Duel sprite sheets (idle, attack, hit, faint in one row), cached locally."""
import os

import httpx
from PyQt6.QtGui import QImage

from cg import art
from cg.config import DATA, ROOT

CACHE = os.path.join(DATA, "cache")
FRAMES = ("idle", "attack", "hit", "faint")
ANIMS = FRAMES + ("drag",)
BUNDLE = os.path.join(ROOT, "static", "ghosts")     # the Manus asset pack, shipped offline


def _strip(path):
    """A 2-frame 128x64 animation strip -> [QImage, QImage]."""
    img = QImage(path)
    if img.isNull():
        return None
    w = img.width() // 2
    return [img.copy(0, 0, w, img.height()), img.copy(w, 0, w, img.height())]


def _bbox(img, thresh=150):   # high: skips the soft floor shadow and glow
    xs, ys = [], []
    for y in range(img.height()):
        for x in range(img.width()):
            if img.pixelColor(x, y).alpha() > thresh:
                xs.append(x); ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def trim(anims, pad=2):
    """Crop the empty padding (and floor shadow) so the creature fills the drawn size.
    One square crop for every frame, sized from the idle frames (attack/hit effects sit near the edges)."""
    boxes = [b for f in anims["idle"] if (b := _bbox(f))]
    if not boxes:
        return anims
    f0 = anims["idle"][0]
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    side = min(max(x1 - x0, y1 - y0) + 1 + 2 * pad, f0.width(), f0.height())
    cx, cy = (x0 + x1 + 1) / 2, (y0 + y1 + 1) / 2
    left = int(min(max(cx - side / 2, 0), f0.width() - side))
    top = int(min(max(cy - side / 2, 0), f0.height() - side))
    return {k: [f.copy(left, top, side, side) for f in v] for k, v in anims.items()}


def load_species(species):
    """Bundled animations for a species: {idle, attack, hit, faint, drag: [2 frames]} or None."""
    s = str(species or "").strip().lower()
    if not s.isalnum():
        return None
    out = {}
    for a in ANIMS:
        p = os.path.join(BUNDLE, "animations", f"{s}-{a}.png")
        fr = _strip(p) if os.path.exists(p) else None
        if not fr:
            return None
        out[a] = fr
    return trim(out)


def sheet_to_anims(frames):
    """A 4-frame battle sheet -> the same shape as load_species (one frame each; drag reuses attack)."""
    d = {a: [f] for a, f in zip(FRAMES, frames)}
    d["drag"] = d["attack"]
    return trim(d)


def bundled_cry(species):
    s = str(species or "").strip().lower()
    p = os.path.join(BUNDLE, "cries", f"{s}.mp3")
    return p if s.isalnum() and os.path.exists(p) else None


def fx_frames(name):
    """fx/evolve.png, fx/lostsoul.png: 8 square frames in a row."""
    img = QImage(os.path.join(BUNDLE, "fx", f"{name}.png"))
    if img.isNull():
        return []
    h = img.height()
    return [img.copy(i * h, 0, h, h) for i in range(img.width() // h)]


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
