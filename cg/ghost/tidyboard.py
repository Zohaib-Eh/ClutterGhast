"""The tidy board: your messy demo folder as a pile of files your ghost carries into folders, one by one.

Click-through and drawn by us (not Explorer), so the cursor path always lines up. Every drop is a real move on disk.
"""
import math
import os
import random
import time

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QWidget

from cg import tidy

NIGHT, DUSK, TEAL, MOSS, WISP, DIM, HEX = "#0d0b1f", "#1a1033", "#2de2c5", "#7dffb0", "#eef1ff", "#9a93c4", "#ff5c8a"
FOLDERS = ["Images", "Docs", "Archives", "Code", "Other"]
TINT = {"Images": "#7dffb0", "Docs": "#eef1ff", "Archives": "#ffc861", "Code": "#2de2c5", "Other": "#c49bff"}
THUMB = 52


class TidyBoard(QWidget):
    def __init__(self, run):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.run = run
        g = QGuiApplication.primaryScreen().availableGeometry()
        w, h = min(900, g.width() - 60), min(560, g.height() - 60)
        self.setGeometry(g.left() + (g.width() - w) // 2, g.top() + (g.height() - h) // 2, w, h)
        self.prompt = ""
        self.finished = False
        self.holding, self.cursor = None, None
        self.counts = {f: 0 for f in FOLDERS}
        self.bounce = {}                    # folder -> t of last drop
        self.puffs = []                     # (x, y, t) local
        self.opened = time.monotonic()
        self.loose = {}                     # name -> (local QPointF centre, angle, pixmap|None, bucket)
        rnd = random.Random(len(run.moves))
        cols = max(1, (w - 80) // 78)
        for i, (name, rel) in enumerate(run.moves):
            bucket = rel.split(os.sep)[0].split("/")[0]
            cx = 60 + (i % cols) * 78 + rnd.uniform(-18, 18)
            cy = 90 + (i // cols) * 80 + rnd.uniform(-16, 16)
            pix = None
            if bucket == "Images":
                p = QPixmap(os.path.join(run.dir, name))
                if not p.isNull():
                    pix = p.scaled(THUMB, THUMB, Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
            self.loose[name] = (QPointF(cx, min(cy, h - 190)), rnd.uniform(-14, 14), pix, bucket)
        self.slot = {f: QPointF(w * (i + 0.5) / len(FOLDERS), h - 70) for i, f in enumerate(FOLDERS)}

    # ------------------------------------------------------------ for the plan
    def items_global(self):
        o = QPointF(self.x(), self.y())
        out = []
        for name, (pt, _, _, bucket) in self.loose.items():
            f = self.slot.get(bucket, self.slot["Other"])
            out.append((name, (pt.x() + o.x(), pt.y() + o.y()), (f.x() + o.x(), f.y() + o.y() - 10)))
        return out

    def set_state(self, holding, cursor):
        self.holding, self.cursor = holding, cursor
        self.update()

    def drop(self, name):
        item = self.loose.pop(name, None)
        if not item:
            return
        b = item[3] if item[3] in self.counts else "Other"
        self.counts[b] += 1
        now = time.monotonic()
        self.bounce[b] = now
        f = self.slot[b]
        self.puffs.append((f.x(), f.y() - 30, now))
        self.update()

    # ------------------------------------------------------------ drawing
    def _file(self, p, centre, angle, pix, bucket, name, lifted=False):
        p.save()
        p.translate(centre)
        p.rotate(0 if lifted else angle)
        if lifted:
            p.scale(1.15, 1.15)
        r = QRectF(-THUMB / 2, -THUMB / 2, THUMB, THUMB)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawRoundedRect(r.translated(3, 4), 6, 6)
        if pix:
            p.drawPixmap(QRectF(-pix.width() / 2, -pix.height() / 2, pix.width(), pix.height()), pix,
                         QRectF(pix.rect()))
        else:                                # a little page with its extension
            p.setBrush(QColor(TINT.get(bucket, WISP)))
            p.drawRoundedRect(QRectF(-20, -26, 40, 52), 5, 5)
            p.setPen(QColor(NIGHT))
            p.setFont(QFont("Bahnschrift", 9, QFont.Weight.DemiBold))
            ext = (os.path.splitext(name)[1][1:] or "?").upper()[:4]
            p.drawText(QRectF(-20, -6, 40, 16), int(Qt.AlignmentFlag.AlignCenter), ext)
        if not lifted:
            p.setPen(QColor(DIM))
            p.setFont(QFont("Bahnschrift", 7))
            short = name if len(name) <= 14 else name[:12] + "…"
            p.drawText(QRectF(-38, THUMB / 2 + 1, 76, 12), int(Qt.AlignmentFlag.AlignCenter), short)
        p.restore()

    def paintEvent(self, _):
        now = time.monotonic()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fade = min(1.0, (now - self.opened) / 0.4)
        p.setOpacity(fade)
        bg = QColor(DUSK)
        bg.setAlpha(240)
        p.setBrush(bg)
        p.setPen(QPen(QColor(TEAL), 2))
        p.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 18, 18)
        # title
        p.setPen(QColor(WISP))
        p.setFont(QFont("Bahnschrift", 15))
        left = len(self.loose) + (1 if self.holding else 0)
        title = "ClutterghastDemo · all tidy ✨" if self.finished else f"ClutterghastDemo · {len(self.loose)} left"
        p.drawText(QPointF(24, 36), title)
        if self.prompt:
            f = QFont("Palatino Linotype", 12)
            f.setItalic(True)
            p.setFont(f)
            p.setPen(QColor(MOSS))
            p.drawText(QRectF(24, 40, self.width() - 48, 24), int(Qt.AlignmentFlag.AlignRight), self.prompt)
        # loose pile
        for name, (pt, ang, pix, bucket) in self.loose.items():
            if name != self.holding:
                self._file(p, pt, ang, pix, bucket, name)
        # folders
        for f, pt in self.slot.items():
            b = self.bounce.get(f, -9)
            dy = -abs(math.sin((now - b) * 14)) * 10 if now - b < 0.35 else 0
            body = QRectF(pt.x() - 46, pt.y() - 26 + dy, 92, 58)
            col = QColor(TINT[f])
            col.setAlpha(60)
            p.setBrush(col)
            p.setPen(QPen(QColor(TINT[f]), 1.5))
            p.drawRoundedRect(QRectF(body.left(), body.top() - 9, 38, 14), 4, 4)     # tab
            p.drawRoundedRect(body, 8, 8)
            p.setPen(QColor(WISP))
            p.setFont(QFont("Bahnschrift", 10, QFont.Weight.DemiBold))
            p.drawText(body.adjusted(0, 6, 0, -18), int(Qt.AlignmentFlag.AlignCenter), f)
            p.setFont(QFont("Bahnschrift", 13))
            p.drawText(body.adjusted(0, 26, 0, 0), int(Qt.AlignmentFlag.AlignCenter), str(self.counts[f]))
        # puffs
        self.puffs = [(x, y, t) for x, y, t in self.puffs if now - t < 0.6]
        for x, y, t in self.puffs:
            a = (now - t) / 0.6
            p.setOpacity(fade * (1 - a))
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(8):
                ang = i / 8 * math.tau
                p.setBrush(QColor(MOSS if i % 2 else WISP))
                p.drawEllipse(QPointF(x + math.cos(ang) * 30 * a, y + math.sin(ang) * 20 * a), 3, 3)
        p.setOpacity(fade)
        # the file your ghost is carrying, at the cursor
        if self.holding and self.cursor and self.holding in self.loose:
            pt, ang, pix, bucket = self.loose[self.holding]
            c = QPointF(self.cursor[0] - self.x() + 14, self.cursor[1] - self.y() + 22)
            self._file(p, c, ang, pix, bucket, self.holding, lifted=True)
        p.end()


def open_board(demo_dir):
    """-> (TidyRun, TidyBoard) or (None, None) if there's nothing to tidy. Raises tidy.TidyError."""
    run = tidy.TidyRun(demo_dir)
    if not run.moves:
        return None, None
    return run, TidyBoard(run)
