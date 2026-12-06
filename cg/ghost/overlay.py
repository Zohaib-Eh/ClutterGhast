"""Your ghost: a transparent, click-through overlay that floats beside your cursor.

Mood follows the haunt level:
  0-1 helpful (bobs, cheers, tidies)   2 grumbles but helps   3 sulks, refuses help
  4 shakes, glitches, small cursor tugs   5 swoops in, grabs your cursor and drags it
"""
import hashlib
import math
import os
import random
import threading
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import (QColor, QCursor, QFont, QGuiApplication, QPainter, QPixmap,
                         QRadialGradient, QPen)
from PyQt6.QtWidgets import QWidget

from cg.config import DATA, ROOT
from cg.ghost import sprites
from cg.ghost.haunt import DragPlan, user_broke

W, H = 440, 300                 # overlay window size
SIZE = 96                       # drawn ghost size
FOLLOW = (70, 60)               # where your ghost sits relative to the cursor
HOVER_PX = 52
NIGHT, TEAL, MOSS, WISP, HEX, AMBER = "#0d0b1f", "#2de2c5", "#7dffb0", "#eef1ff", "#ff5c8a", "#ffc861"

LINES = {
    2: ["Hmm. Things are piling up over there.", "I'll help. Grudgingly."],
    3: ["Clean your desk first.", "Not helping in that mess."],
    4: ["Something stirs in your clutter...", "Your cursor looks lonely.", "I could just... borrow that."],
    5: ["THIS DESK IS MINE NOW.", "Tidy up, or I keep your cursor.", "Hehehe. Catch me."],
}
SFX = os.path.join(ROOT, "static", "sfx")


class Sound:
    """mp3/wav through QtMultimedia. Silent if the backend isn't there."""

    def __init__(self):
        self.players = []
        try:
            from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
            self._mk = lambda: (QMediaPlayer(), QAudioOutput())
        except Exception:
            self._mk = None

    def play(self, path, volume=0.8):
        if not self._mk or not path or not os.path.exists(path):
            return
        self.players = [(p, o) for p, o in self.players if p.isPlaying()][-6:]
        p, o = self._mk()
        p.setAudioOutput(o)
        o.setVolume(volume)
        p.setSource(QUrl.fromLocalFile(os.path.abspath(path)))
        p.play()
        self.players.append((p, o))

    def sfx(self, name, volume=0.6):
        self.play(os.path.join(SFX, name + ".mp3"), volume)


class GhostOverlay(QWidget):
    ghost_ready = pyqtSignal(dict, object, object)     # ghost, sheet path, cry path
    tts_ready = pyqtSignal(str)

    def __init__(self, cfg):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.resize(W, H)
        self.cfg = cfg
        self.sound = Sound()
        self.frames = [QPixmap.fromImage(i) for i in sprites.placeholder()]
        self.ghost = None               # bonded ghost dict
        self.key = None                 # (id, species, stage) currently shown
        self.level = 0
        self.suspicious = False
        self.plan = None
        self.plan_began = False
        self.last_set = None
        self.next_haunt = time.monotonic() + 6
        self.next_line = time.monotonic() + 20
        self.hit_until = 0.0
        self.speech = ("", 0.0)
        self.pops = []                  # (text, t0)
        self.anim = (None, 0.0, 0.0)    # (kind, t0, duration)
        self.swap_to = None
        c = QCursor.pos()
        self.gpos = QPointF(c.x() + FOLLOW[0], c.y() + FOLLOW[1])
        self.ghost_ready.connect(self._apply_ghost)
        self.tts_ready.connect(lambda p: self.sound.play(p, 1.0))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)

    # ------------------------------------------------------------ inputs
    def on_haunt(self, level):
        prev, self.level = self.level, level
        if level < 4 and self.plan:
            self.plan = None
        if level >= 3 and level > prev:
            self.say(random.choice(LINES[min(level, 5)]), voice=level >= 4)
        elif level <= 1 and prev >= 3:
            self.say("Ahh. Much better. I can breathe again.", voice=True)
            self.anim = ("cheer", time.monotonic(), 1.4)
        if level >= 4:
            self.next_haunt = min(self.next_haunt, time.monotonic() + 3)

    def on_event(self, e):
        t, now = e.get("type"), time.monotonic()
        if t == "points":
            self.pops.append((e.get("text") or "+XP", now))
        elif t == "cleansed":
            self.anim = ("cheer", now, 1.6)
            self.say("You cleaned your desk! I feel so light.", voice=True)
        elif t == "unlocked":
            self.anim = ("celebrate", now, 3.0)
            name = (e.get("soul") or {}).get("name") or e.get("text") or "a Lost Soul"
            self.say(f"A Lost Soul found us! {name} joined your roster.", voice=True)
        elif t == "suspicious":
            self.suspicious = True
            self.say("...I see you. Uncover the camera.", voice=True)
        elif t == "ok":
            self.suspicious = False

    def on_ghost(self, g):
        """Bonded ghost from Ghost Duel. Download off-thread; swap on the Qt thread."""
        key = (g.get("id"), g.get("species"), g.get("stage"))
        if key == self.key:
            self.ghost = g          # same ghost, new level/xp
            return
        def work():
            sheet, cry = sprites.cache_assets(g)
            self.ghost_ready.emit(g, sheet, cry)
        threading.Thread(target=work, daemon=True).start()

    def _apply_ghost(self, g, sheet, cry):
        key = (g.get("id"), g.get("species"), g.get("stage"))
        if key == self.key:
            return
        frames = sprites.load_sheet(sheet, self.cfg.frame_w, self.cfg.frame_h) if sheet else None
        evolved = self.key is not None and self.key[0] == key[0] and key[2] != self.key[2]
        self.key, self.ghost = key, g
        self.swap_to = [QPixmap.fromImage(f) for f in frames] if frames else self.frames
        self.anim = ("swap", time.monotonic(), 1.4)
        self.sound.play(cry, 1.0)
        name = g.get("name", "your ghost")
        self.say(f"I evolved! Still {name}, still yours." if evolved else f"I'm {name}! Your ghost now.",
                 voice=True)

    def say(self, text, secs=4.0, voice=False):
        self.speech = (text, time.monotonic() + secs)
        if voice:
            threading.Thread(target=self._tts, args=(text,), daemon=True).start()

    def _tts(self, text):
        try:
            import asyncio
            import edge_tts
            d = os.path.join(DATA, "tts")
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, hashlib.md5(text.encode()).hexdigest() + ".mp3")
            if not os.path.exists(p):
                asyncio.run(edge_tts.Communicate(text, "en-GB-RyanNeural", rate="-5%", pitch="-8Hz").save(p))
            self.tts_ready.emit(p)
        except Exception:
            pass                    # offline: the speech bubble is enough

    # ------------------------------------------------------------ motion
    def _screen(self, pt):
        s = QGuiApplication.screenAt(pt) or QGuiApplication.primaryScreen()
        g = s.geometry()
        return (g.left(), g.top(), g.right(), g.bottom())

    def tick(self):
        if not self.isVisible():          # hidden ghost (Ctrl+Alt+D) never touches the cursor
            self.plan = None
            return
        now = time.monotonic()
        cur = QCursor.pos()
        c = (cur.x(), cur.y())
        if self.plan:
            self._run_plan(now, c)
        else:
            tx, ty = c[0] + FOLLOW[0], c[1] + FOLLOW[1]
            k = 0.10 if self.level < 3 else 0.06
            self.gpos = QPointF(self.gpos.x() + (tx - self.gpos.x()) * k, self.gpos.y() + (ty - self.gpos.y()) * k)
            if self.level >= 4 and now >= self.next_haunt and self.anim[0] != "swap":
                self.plan = DragPlan(c, (self.gpos.x(), self.gpos.y()), now, self._screen(cur),
                                     tug=self.level == 4)
                self.plan_began, self.last_set = False, None
                self.sound.sfx("flicker")
            if self.level >= 2 and now >= self.next_line:
                self.next_line = now + random.uniform(25, 40)
                self.say(random.choice(LINES[min(self.level, 5)]), voice=self.level >= 4)
                if self.level >= 5:
                    self.sound.sfx("sting")
                elif self.level >= 3:
                    self.sound.sfx("whisper" if self.level == 4 else "grumble")
        self.move(int(self.gpos.x() - W / 2), int(self.gpos.y() - H + SIZE))
        self.update()

    def _run_plan(self, now, c):
        p = self.plan
        ph = p.phase(now)
        if ph == "grab" and not getattr(p, "grumbled", False):
            p.grumbled = True
            self.sound.sfx("grumble")
        if ph == "drag":
            if not self.plan_began:
                p.begin_drag(c)
                self.plan_began = True
                self.sound.sfx("swoop")
            elif self.last_set and user_broke(self.last_set, c):
                self._end_plan(now, broke=True)          # you fought it off
                return
            tx, ty = p.cursor_target(now)
            QCursor.setPos(int(tx), int(ty))
            self.last_set = (int(tx), int(ty))
        elif ph == "done":
            self._end_plan(now)
            return
        gx, gy = p.ghost_pos(now, c)
        self.gpos = QPointF(gx, gy)

    def _end_plan(self, now, broke=False):
        tug = self.plan.tug
        self.plan = None
        if broke:
            self.hit_until = now + 0.8
            self.say("Ow! Fine, keep your cursor.")
        elif not tug:
            self.say(random.choice(["Hehehe.", "Mine for a second!", "Tidy up and I'll stop."]))
        lo, hi = (15, 25) if self.level == 4 else (10, 20)
        self.next_haunt = now + random.uniform(lo, hi)

    # ------------------------------------------------------------ drawing
    def _frame_index(self, now):
        if now < self.hit_until:
            return 2
        if self.plan and self.plan.phase(now) in ("lock", "swoop", "grab", "drag"):
            return 1
        if self.level == 3 and int(now / 4) % 3 == 0:
            return 3                                     # sulking flop
        return 0

    def paintEvent(self, _):
        now = time.monotonic()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.gpos.x() - self.x()
        cy = self.gpos.y() - self.y()
        lvl = self.level
        # mood
        if lvl <= 2:
            cy += math.sin(now * 2.2) * 6
        elif lvl == 3:
            cy += math.sin(now * 1.1) * 3 + 4
        if lvl >= 4 or self.suspicious:
            amp = 2 if self.suspicious and lvl < 4 else (3 if lvl == 4 else 6)
            cx += random.uniform(-amp, amp)
            cy += random.uniform(-amp, amp)
        kind, t0, dur = self.anim
        t = (now - t0) / dur if kind else 1
        sx = sy = 1.0
        flash = 0.0
        if kind and t < 1:
            if kind == "cheer":
                cy -= abs(math.sin(t * math.pi * 3)) * 26 * (1 - t)
            elif kind == "celebrate":
                cy -= abs(math.sin(t * math.pi * 4)) * 30 * (1 - t)
                sx = sy = 1 + 0.15 * math.sin(t * math.pi)
            elif kind == "swap":
                sx = abs(math.cos(t * math.pi * 3))
                flash = max(0.0, 1 - abs(t - 0.5) * 4)
                if t >= 0.5 and self.swap_to:
                    self.frames, self.swap_to = self.swap_to, None
        elif kind:
            if self.swap_to:
                self.frames, self.swap_to = self.swap_to, None
            self.anim = (None, 0, 0)
        # glow behind
        glow = AMBER if self.suspicious else (MOSS if lvl <= 1 else TEAL if lvl <= 3 else HEX)
        if self.plan and self.plan.phase(now) == "lock":
            glow = HEX if int(now * 12) % 2 else NIGHT
        g = QRadialGradient(QPointF(cx, cy - SIZE / 2), SIZE * 0.9)
        col = QColor(glow)
        col.setAlpha(110 if lvl >= 4 else 70)
        g.setColorAt(0, col)
        col.setAlpha(0)
        g.setColorAt(1, col)
        p.setBrush(g)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy - SIZE / 2), SIZE * 0.9, SIZE * 0.9)
        # the ghost
        frame = self.frames[self._frame_index(now) % len(self.frames)]
        w, h = SIZE * sx, SIZE * sy
        rect = QRectF(cx - w / 2, cy - h, w, h)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        if lvl >= 4 and random.random() < (0.25 if lvl == 4 else 0.5):   # glitch ghosts
            p.setOpacity(0.35)
            for dx, dy in ((random.uniform(-14, 14), 0), (0, random.uniform(-8, 8))):
                p.drawPixmap(rect.translated(dx, dy), frame, QRectF(frame.rect()))
        p.setOpacity(0.75 if lvl == 3 else 1.0)
        p.drawPixmap(rect, frame, QRectF(frame.rect()))
        if flash > 0:
            p.setOpacity(flash)
            p.setBrush(QColor(WISP))
            p.drawEllipse(rect.center(), w * 0.7 + 10, h * 0.7 + 10)
        p.setOpacity(1.0)
        if kind == "celebrate" and t < 1:
            rnd = random.Random(int(t0 * 1000))
            for i in range(18):
                a = rnd.uniform(0, math.tau)
                r = 30 + t * rnd.uniform(60, 120)
                p.setBrush(QColor(rnd.choice([MOSS, TEAL, WISP, AMBER])))
                p.drawEllipse(QPointF(cx + math.cos(a) * r, cy - SIZE / 2 + math.sin(a) * r), 3, 3)
        # +XP pops
        self.pops = [(s, t1) for s, t1 in self.pops if now - t1 < 1.4]
        f = QFont("Bahnschrift", 13, QFont.Weight.DemiBold)
        p.setFont(f)
        for i, (s, t1) in enumerate(self.pops):
            a = (now - t1) / 1.4
            p.setOpacity(1 - a)
            p.setPen(QColor(MOSS))
            p.drawText(QPointF(cx + 34, cy - SIZE * 0.6 - a * 40 - i * 18), s)
        p.setOpacity(1.0)
        # speech or hover card
        top = cy - SIZE - 12
        cur = QCursor.pos()
        hover = math.hypot(cur.x() - self.gpos.x(), cur.y() - (self.gpos.y() - SIZE / 2)) < HOVER_PX
        text, until = self.speech
        if text and now < until:
            self._bubble(p, cx, top, text)
        elif hover and not self.plan:
            self._card(p, cx, top)
        p.end()

    def _bubble(self, p, cx, bottom, text):
        f = QFont("Palatino Linotype", 12)
        f.setItalic(True)
        p.setFont(f)
        r = p.boundingRect(QRectF(0, 0, 260, 200), int(Qt.TextFlag.TextWordWrap), text)
        box = QRectF(cx - r.width() / 2 - 12, bottom - r.height() - 16, r.width() + 24, r.height() + 14)
        box.moveLeft(max(4, min(box.left(), W - box.width() - 4)))
        bg = QColor(WISP)
        bg.setAlpha(236)
        p.setBrush(bg)
        p.setPen(QPen(QColor(TEAL), 1.5))
        p.drawRoundedRect(box, 12, 12)
        p.setPen(QColor(NIGHT))
        p.drawText(box.adjusted(12, 7, -12, -7), int(Qt.TextFlag.TextWordWrap), text)

    def _card(self, p, cx, bottom):
        g = self.ghost or {}
        name = g.get("name") or "Your ghost"
        sub = f"Lv {g.get('level', 1)}  ·  {g.get('species', 'not linked')}" if g else "Link your desk to meet me"
        box = QRectF(cx - 95, bottom - 62, 190, 56)
        box.moveLeft(max(4, min(box.left(), W - box.width() - 4)))
        bg = QColor(NIGHT)
        bg.setAlpha(235)
        p.setBrush(bg)
        p.setPen(QPen(QColor(TEAL), 1.2))
        p.drawRoundedRect(box, 10, 10)
        p.setPen(QColor(WISP))
        p.setFont(QFont("Bahnschrift", 11, QFont.Weight.DemiBold))
        p.drawText(QPointF(box.left() + 12, box.top() + 19), name)
        p.setPen(QColor("#9a93c4"))
        p.setFont(QFont("Bahnschrift", 9))
        p.drawText(QPointF(box.left() + 12, box.top() + 34), sub)
        bar = QRectF(box.left() + 12, box.top() + 42, box.width() - 24, 5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 30))
        p.drawRoundedRect(bar, 2, 2)
        p.setBrush(QColor(MOSS))
        p.drawRoundedRect(QRectF(bar.left(), bar.top(), bar.width() * ((g.get("xp", 0) % 100) / 100), 5), 2, 2)
