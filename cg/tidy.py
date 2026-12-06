"""Your ghost tidies your PC: sorts files in a marked demo folder. Preview + token, never deletes, undo."""
import json
import os
import secrets
import shutil
import time

MARKER = ".clutterghast-demo"
UNDO = ".clutterghast-undo.json"
TOKEN_TTL = 120
BUCKETS = {
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".heic"},
    "Docs": {".txt", ".md", ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".csv", ".rtf"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Code": {".py", ".js", ".ts", ".html", ".css", ".json", ".c", ".cpp", ".java", ".ipynb"},
}
_pending = {}   # token -> (dir, moves, expires)


def _hide(path):
    """Keep our marker/undo files out of the way in Explorer."""
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetFileAttributesW(path, 2)        # FILE_ATTRIBUTE_HIDDEN


class TidyError(Exception):
    pass


def _check(d):
    d = os.path.abspath(os.path.expanduser(d))
    if not os.path.isfile(os.path.join(d, MARKER)):
        raise TidyError(f"I only tidy folders with a {MARKER} file in them.")
    return d


def _bucket(name):
    ext = os.path.splitext(name)[1].lower()
    return next((b for b, exts in BUCKETS.items() if ext in exts), "Other")


def _free(path):
    base, ext = os.path.splitext(path)
    n = 1
    while os.path.exists(path):
        path = f"{base} ({n}){ext}"
        n += 1
    return path


def preview(d):
    d = _check(d)
    moves = []
    for name in sorted(os.listdir(d)):
        src = os.path.join(d, name)
        if name in (MARKER, UNDO) or name.startswith(".") or not os.path.isfile(src):
            continue
        moves.append([name, os.path.join(_bucket(name), name)])
    token = secrets.token_urlsafe(8)
    _pending[token] = (d, moves, time.time() + TOKEN_TTL)
    return {"token": token, "moves": moves, "dir": d}


def apply(d, token):
    d = _check(d)
    p = _pending.pop(token, None)
    if not p or p[0] != d or time.time() > p[2]:
        raise TidyError("That tidy preview expired. Ask for a new one.")
    done = []
    for name, rel in p[1]:
        src = os.path.join(d, name)
        if not os.path.isfile(src):
            continue
        dst = _free(os.path.join(d, rel))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)                      # move, never delete
        done.append([os.path.relpath(dst, d), name])
    if not done:                                   # nothing moved: keep the last undo log
        return {"moved": 0}
    with open(os.path.join(d, UNDO), "w", encoding="utf-8") as f:
        json.dump(done, f)
    return {"moved": len(done)}


def undo(d):
    d = _check(d)
    log = os.path.join(d, UNDO)
    if not os.path.exists(log):
        return {"restored": 0}
    with open(log, encoding="utf-8") as f:
        done = json.load(f)
    n = 0
    for rel, name in done:
        src = os.path.join(d, rel)
        if os.path.isfile(src):
            shutil.move(src, _free(os.path.join(d, name)))
            n += 1
            try:
                os.rmdir(os.path.dirname(src))     # only removes empty folders we made
            except OSError:
                pass
    os.remove(log)
    return {"restored": n}


DEMO_FILES = [
    # Images
    "IMG_20261203_224510.jpg", "IMG_20261203_224511.jpg", "Screenshot 2026-12-06 093012.png",
    "Screenshot 2026-12-06 093015.png", "Screenshot (47).png", "meme (3).jpg", "meme (3) (1).jpg",
    "holiday final.png", "profile pic NEW.png", "desk before.jpg", "whiteboard.jpg", "cat.png",
    # Docs
    "notes.txt", "notes (1).txt", "notes final FINAL.txt", "TODO!!!.md", "invoice_0423.pdf",
    "invoice_0423 (1).pdf", "CV_v7_actually_final.docx", "budget 2026.xlsx", "meeting notes copy.docx",
    "hackathon pitch draft.pptx", "receipts.csv", "lecture 5 slides.pdf", "read me later.txt",
    # Archives
    "backup.zip", "backup (2).zip", "old project.zip", "photos_export.7z",
    # Code
    "script.py", "script_old.py", "test2.py", "index.html", "styles copy.css", "data.json", "untitled.ipynb",
    # Other
    "setup.exe", "mystery.bin", "Untitled", "download (4)", "temp.tmp", "song.mp3",
]


def _demo_image(path, seed):
    """A small, colourful, believable 'photo' so Explorer shows real thumbnails."""
    import cv2
    import numpy as np
    rng = np.random.default_rng(seed)
    img = np.zeros((180, 240, 3), np.uint8)
    img[:] = rng.integers(40, 200, 3)
    for _ in range(int(rng.integers(4, 10))):
        c = tuple(int(v) for v in rng.integers(0, 255, 3))
        x, y = int(rng.integers(0, 220)), int(rng.integers(0, 160))
        if rng.random() < 0.5:
            cv2.circle(img, (x, y), int(rng.integers(10, 50)), c, -1)
        else:
            cv2.rectangle(img, (x, y), (x + int(rng.integers(20, 90)), y + int(rng.integers(15, 60))), c, -1)
    cv2.putText(img, os.path.splitext(os.path.basename(path))[0][:14], (8, 170),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.imwrite(path, img)


def make_demo(d):
    """Create the demo folder with marker + a really messy pile of files (for the stage)."""
    d = os.path.abspath(os.path.expanduser(d))
    if os.path.isdir(d) and os.listdir(d) and not os.path.exists(os.path.join(d, MARKER)):
        return d                                   # a real folder: never mark it ourselves
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, MARKER), "a").close()
    _hide(os.path.join(d, MARKER))
    for i, n in enumerate(DEMO_FILES):
        p = os.path.join(d, n)
        if os.path.exists(p) or os.path.exists(os.path.join(d, _bucket(n), n)):
            continue                               # already there, loose or sorted
        if n.lower().endswith((".png", ".jpg")):
            _demo_image(p, i)
        elif n.lower().endswith(".zip"):
            import zipfile
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("readme.txt", "clutterghast demo archive")
        else:
            with open(p, "w", encoding="utf-8") as f:
                f.write(f"clutterghast demo file: {n}")
    return d


class TidyRun:
    """One file at a time, so your ghost can carry each into its folder. Undo covers whatever moved."""

    def __init__(self, d):
        self.dir = _check(d)
        self.moves = [(n, rel) for n, rel in preview(self.dir)["moves"]]
        self.done = []

    @property
    def left(self):
        moved = {n for _, n in self.done}
        return sum(1 for n, _ in self.moves if n not in moved)

    def step(self, name):
        rel = dict(self.moves).get(name)
        src = os.path.join(self.dir, name)
        if not rel or not os.path.isfile(src) or any(n == name for _, n in self.done):
            return None
        dst = _free(os.path.join(self.dir, rel))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)                          # move, never delete
        self.record(name, os.path.relpath(dst, self.dir))
        return os.path.relpath(dst, self.dir)

    def record(self, name, rel_dst):
        """Log a move (ours, or one Explorer did on our drag) so undo can put it back."""
        self.done.append([rel_dst, name])
        log = os.path.join(self.dir, UNDO)
        if os.path.exists(log):
            os.remove(log)                                         # hidden files refuse "w" on Windows
        with open(log, "w", encoding="utf-8") as f:
            json.dump(self.done, f)
        _hide(log)
