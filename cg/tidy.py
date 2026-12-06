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


def make_demo(d):
    """Create the demo folder with marker + a messy pile of files (for the stage)."""
    d = os.path.abspath(os.path.expanduser(d))
    if os.path.isdir(d) and os.listdir(d) and not os.path.exists(os.path.join(d, MARKER)):
        return d                                   # a real folder: never mark it ourselves
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, MARKER), "a").close()
    for n in ("holiday.png", "meme (3).jpg", "notes final FINAL.txt", "invoice.pdf", "budget.xlsx",
              "script.py", "backup.zip", "screenshot 2026-12-06.png", "todo.md", "mystery.bin"):
        p = os.path.join(d, n)
        if not os.path.exists(p):
            with open(p, "w") as f:
                f.write("clutterghast demo file\n")
    return d
