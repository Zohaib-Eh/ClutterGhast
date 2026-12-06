"""Pixel ghost art drawn in code: placeholder ghost + mock sprite sheets (idle, attack, hit, faint)."""
import numpy as np

BODY = [
    "......XXXX......",
    "....XXXXXXXX....",
    "...XXXXXXXXXX...",
    "..XXXXXXXXXXXX..",
    "..XXXXXXXXXXXX..",
    ".XXXEEXXXXEEXXX.",
    ".XXXEEXXXXEEXXX.",
    ".XXXXXXXXXXXXXX.",
    ".XXXXXXMMXXXXXX.",
    ".XXXXXXXXXXXXXX.",
    ".XXXXXXXXXXXXXX.",
    ".XXXXXXXXXXXXXX.",
    ".XXXXXXXXXXXXXX.",
    ".XXXXXXXXXXXXXX.",
    ".XX.XXX..XXX.XX.",
    ".X...X....X...X.",
]


def _frame(body, eye, glow, pose):
    g = np.zeros((16, 16, 4), np.uint8)
    rows = [list(r) for r in BODY]
    if pose == "attack":        # arms out, mouth wide
        for y in (7, 8):
            rows[y][0] = "X"; rows[y][15] = "X"
        rows[8][6] = rows[8][9] = "M"; rows[9][6:10] = list("MMMM")
    if pose == "hit":           # X eyes
        for y, x in ((5, 4), (6, 5), (5, 10), (6, 11)):
            rows[y][x] = "X"
    for y, r in enumerate(rows):
        for x, c in enumerate(r):
            if c == "X":
                g[y, x] = (*body, 255)
            elif c in "EM":
                g[y, x] = (*eye, 255)
    if pose == "faint":         # sink + fade
        g = np.roll(g, 4, axis=0); g[:4] = 0; g[..., 3] = (g[..., 3] * 0.45).astype(np.uint8)
    # soft outer glow
    a = g[..., 3] > 0
    halo = np.zeros_like(a)
    halo[1:] |= a[:-1]; halo[:-1] |= a[1:]; halo[:, 1:] |= a[:, :-1]; halo[:, :-1] |= a[:, 1:]
    halo &= ~a
    g[halo] = (*glow, 90)
    return g


def sheet(body=(238, 241, 255), eye=(26, 16, 51), glow=(45, 226, 197), size=64):
    """RGBA uint8 array (size, 4*size, 4)."""
    frames = [_frame(body, eye, glow, p) for p in ("idle", "attack", "hit", "faint")]
    row = np.concatenate(frames, axis=1)
    k = size // 16
    return np.kron(row, np.ones((k, k, 1), np.uint8))


def save_png(path, rgba):
    import cv2
    cv2.imwrite(path, cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))
