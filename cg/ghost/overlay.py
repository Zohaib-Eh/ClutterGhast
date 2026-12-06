"""Your ghost: a cursor-sized, click-through overlay that lives in a home spot (bottom right).

It leaves home only with a reason (see brain.decide):
  tidy desk + you're away   -> takes your cursor, traces a heart, leaves a gift, tidies the demo folder
  messy desk + you're working -> visits your cursor to tug (4) or grab and drag it (5)
Any real input during a visit sends it home.
"""
import hashlib
import math
import os
import random
import threading
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import (QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QLinearGradient, QPainter, QPixmap,
                         QRadialGradient, QPen)
from PyQt6.QtWidgets import QWidget

from cg.config import DATA, ROOT
from cg import tidy
from cg.ghost import sprites
from cg.ghost.boardplan import BoardPlan
from cg.ghost.brain import HeartPlan, decide, idle_seconds
from cg.ghost.explorer import Cancelled, ExplorerTidy
from cg.ghost.tidyboard import open_board


class ExplorerPlan:
    """Your ghost is dragging files in Explorer; the work runs on a thread, this just tracks it."""
    tug = False

    def __init__(self, job, now):
        self.job, self.t0 = job, now
        self.finished, self.result = False, (0, False)

    def phase(self, now):
        return "carry"
from cg.ghost.haunt import DragPlan, user_broke

W, H = 320, 200                 # overlay window size
# Ghost Duel's palette and type (static/fonts: Press Start 2P + Nunito, OFL)
NIGHT, TEAL, MOSS, WISP, HEX, AMBER = "#0b0718", "#5eead4", "#7ef0a0", "#ece7ff", "#ff6b8b", "#ffd166"
PANEL, LINE, MUTED, PAPER, PAPER_EDGE, INK, PURPLE = ("#1d1438", "#aa94f0", "#a79dcb", "#f4e8cf", "#c9ac7c",
                                                      "#2b2142", "#8d7bff")
PIXEL, SANS = "Press Start 2P", "Nunito"
FONTS = os.path.join(os.path.dirname(__file__), "..", "..", "static", "fonts")


def _load_fonts():
    global SANS
    from PyQt6.QtGui import QFontDatabase
    for f in ("pressstart2p-latin.ttf", "nunito-latin.ttf"):
        fams = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(os.path.join(FONTS, f)))
        if f.startswith("nunito") and fams:
            SANS = fams[0]                       # the variable font registers as "Nunito ExtraLight"


def sans(pt, weight=QFont.Weight.Bold):
    f = QFont(SANS, pt)
    f.setWeight(weight)
    return f


def pixel(pt):
    f = QFont(PIXEL, pt)
    f.setStyleStrategy(QFont.StyleStrategy.NoAntialias)
    return f

LINES = {
    2: ["Hmm. Things are piling up over there.", "I'll help. Grudgingly."],
    3: ["Clean your desk first.", "Not helping in that mess."],
    4: ["Something stirs in your clutter...", "Your cursor looks lonely.", "I could just... borrow that."],
    5: ["THIS DESK IS MINE NOW.", "Tidy up, or I keep your cursor.", "Hehehe. Catch me."],
}
SFX = os.path.join(ROOT, "static", "sfx")


def xp_frac(g):
    """XP bar fill. Ghost Duel sends xp_to_next (XP still needed); the mock doesn't (100 XP per level)."""
    xp = g.get("xp") or 0
    if g.get("xp_to_next") is not None:
        total = xp + g["xp_to_next"]
        return xp / total if total else 0
    return (xp % 100) / 100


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
    said = pyqtSignal(str)                             # say() from worker threads
    explorer_ready = pyqtSignal(object, bool)          # (ExplorerTidy or None, run right away)

    def __init__(self, cfg):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        _load_fonts()
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.resize(W, H)
        self.cfg = cfg
        self.sound = Sound()
        # before linking: a wandering wisp from the pack (the drawn ghost is only a last resort)
        self.anims = self._pix(sprites.load_species("eek") or sprites.sheet_to_anims(sprites.placeholder()))
        self.fx = ([], 0.0, 0.0)        # (frames, t0, duration): evolve / lost-soul effect
        self.fx_sheets = {n: [QPixmap.fromImage(i) for i in sprites.fx_frames(n)] for n in ("evolve", "lostsoul")}
        self.ghost = None               # bonded ghost dict
        self.key = None                 # (id, species, stage) currently shown
        self.level = 0
        self.suspicious = False
        self.plan = None
        self.plan_began = False
        self.last_set = None
        self.next_haunt = time.monotonic() + 6
        self.next_line = time.monotonic() + 20
        self.quiet_until = 0.0          # a demo script is cueing: no random lines or camera nagging
        self.hit_until = 0.0
        self.speech = ("", 0.0)
        self.pops = []                  # (text, t0)
        self.anim = (None, 0.0, 0.0)    # (kind, t0, duration)
        self.swap_to = None
        self.size = int(cfg.ghost_size)
        self.away_done = False          # one good visit per away stretch
        self.away_since = None          # wall-clock time you went idle
        self.points_since = None        # ledger.points_since, set by the launcher
        self.trail = []                 # heart sparkles (global x, y, t)
        self.board = None               # tidy board window
        self.board_run = None           # its TidyRun
        self.board_armed = 0.0          # Ctrl+Alt+T pressed once: second press until this time runs it
        hx, hy = self._home()
        self.gpos = QPointF(hx, hy)
        self.said.connect(lambda t: self.say(t, voice=True))
        self.explorer = None            # ExplorerTidy on the demo folder, once its window is open
        self.explorer_ready.connect(self._explorer_opened)
        self.ghost_ready.connect(self._apply_ghost)
        self.tts_ready.connect(lambda p: self.sound.play(p, 1.0))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)

    # ------------------------------------------------------------ inputs
    def on_haunt(self, level):
        prev, self.level = self.level, level
        if level < 4 and isinstance(self.plan, DragPlan):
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
            self.fx = (self.fx_sheets["lostsoul"], now, 1.6)
            name = (e.get("soul") or {}).get("name") or e.get("text") or "a Lost Soul"
            self.say(f"A Lost Soul found us! {name} joined your roster.", voice=True)
        elif t == "suspicious":
            self.suspicious = True
            if time.monotonic() >= self.quiet_until:
                self.say("...I see you. Uncover the camera.", voice=True)
        elif t == "ok":
            self.suspicious = False

    def load_now(self, g):
        """Startup: show your linked ghost straight away, without the swap moment."""
        anims = sprites.load_species(g.get("species"))
        if not anims:
            cached = os.path.join(sprites.CACHE, f"{g.get('species')}_{g.get('stage', 1)}.png")
            frames = sprites.load_sheet(cached, self.cfg.frame_w, self.cfg.frame_h)
            anims = sprites.sheet_to_anims(frames) if frames else None
        if anims:
            self.anims = self._pix(anims)
        self.key, self.ghost = (g.get("id"), g.get("species"), g.get("stage")), g

    def on_ghost(self, g):
        """Bonded ghost from Ghost Duel. Download off-thread; swap on the Qt thread."""
        key = (g.get("id"), g.get("species"), g.get("stage"))
        if key == self.key:
            self.ghost = g          # same ghost, new level/xp
            return
        def work():
            cry = sprites.bundled_cry(g.get("species"))
            if sprites.load_species(g.get("species")):    # in the bundled pack: no download
                sheet = None
                if not cry:
                    _, cry = sprites.cache_assets({**g, "sprite_url": ""})
            else:
                sheet, dl_cry = sprites.cache_assets(g)
                cry = cry or dl_cry
            self.ghost_ready.emit(g, sheet, cry)
        threading.Thread(target=work, daemon=True).start()

    def _apply_ghost(self, g, sheet, cry):
        key = (g.get("id"), g.get("species"), g.get("stage"))
        if key == self.key:
            return
        anims = sprites.load_species(g.get("species"))
        if not anims:
            frames = sprites.load_sheet(sheet, self.cfg.frame_w, self.cfg.frame_h) if sheet else None
            anims = sprites.sheet_to_anims(frames or sprites.placeholder())
        evolved = self.key is not None and self.key[0] == key[0] and key[2] != self.key[2]
        self.key, self.ghost = key, g
        self.swap_to = self._pix(anims)
        self.anim = ("swap", time.monotonic(), 1.4)
        self.fx = (self.fx_sheets["evolve"], time.monotonic(), 1.4)
        self.sound.play(cry, 1.0)
        name = g.get("name", "your ghost")
        self.say(f"I evolved! Still {name}, still yours." if evolved else f"I'm {name}! Your ghost now.",
                 voice=True)

    @staticmethod
    def _pix(anims):
        return {k: [QPixmap.fromImage(i) for i in v] for k, v in anims.items()}

    def cue(self, text):
        """A line from the demo script: stays up, and hushes the ghost's own chatter for a while."""
        self.quiet_until = time.monotonic() + 120
        self.say(text, secs=6.0, voice=True)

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

    def _home(self):
        r = QGuiApplication.primaryScreen().availableGeometry()
        return (r.right() - self.size, r.bottom() - 14)

    def tick(self):
        if not self.isVisible():          # hidden ghost (Ctrl+Alt+D) never touches the cursor
            if isinstance(self.plan, ExplorerPlan) and self.plan.job:
                self.plan.job.stop = True
            self.plan = None
            return
        now = time.monotonic()
        cur = QCursor.pos()
        c = (cur.x(), cur.y())
        idle = idle_seconds()
        if idle < 1:
            self.away_done, self.away_since = False, None
        elif self.away_since is None:
            self.away_since = time.time() - idle
        if isinstance(self.plan, HeartPlan) and idle < now - self.plan.t0:
            self.plan = None              # you're back: drop everything, fly home
            self.say("Oh! You're back.")
        if isinstance(self.plan, BoardPlan) and now - self.plan.t0 > 0.6 and idle < now - self.plan.t0 - 0.4:
            self._board_stop()            # you touched something: stop, keep what's sorted
        if self.plan:
            self._run_plan(now, c)
        else:
            hx, hy = self._home()
            self.gpos = QPointF(self.gpos.x() + (hx - self.gpos.x()) * 0.08,
                                self.gpos.y() + (hy - self.gpos.y()) * 0.08)
            mode = decide(self.level, idle, self.cfg.idle_s, self.away_done)
            if self.anim[0] == "swap" or (mode == "good_visit" and now < self.quiet_until):
                mode = "home"                    # a demo script decides when to tidy, not the idle timer
            if mode == "good_visit":
                self.away_done = True
                self._away_visit()
            elif mode == "haunt" and now >= self.next_haunt:
                self.plan = DragPlan(c, (self.gpos.x(), self.gpos.y()), now, self._screen(cur),
                                     tug=self.level == 4)
                self.plan_began, self.last_set = False, None
                self.sound.sfx("flicker")
            if self.level >= 2 and now >= self.next_line and now >= self.quiet_until:
                self.next_line = now + random.uniform(25, 40)
                self.say(random.choice(LINES[min(self.level, 5)]), voice=self.level >= 4)
                if self.level >= 5:
                    self.sound.sfx("sting")
                elif self.level >= 3:
                    self.sound.sfx("whisper" if self.level == 4 else "grumble")
        g = self._screen(cur)               # keep the window (and its bubble) on screen
        x = min(max(self.gpos.x() - W / 2, g[0]), g[2] - W)
        y = min(max(self.gpos.y() - H + self.size, g[1]), g[3] - H)
        self.move(int(x), int(y))
        self.update()

    # ------------------------------------------------------------ tidy board
    def tidy_key(self):
        """Ctrl+Alt+T: first press shows the mess, second press lets your ghost tidy it."""
        now = time.monotonic()
        if self.level > 2:
            self.say("Clean your desk first.", voice=True)
            return
        if self.plan:
            return
        if self.board and now < self.board_armed:
            self._board_start()
            return
        if self.explorer and now < self.board_armed:
            self._explorer_start()
            return
        self._explorer_open(autorun=False)

    # ------------------------------------------------------------ Explorer (the real folder)
    def _explorer_open(self, autorun):
        if self.explorer:
            self._explorer_opened(self.explorer, autorun)
            return
        demo = self.cfg.demo_dir
        self.plan = ExplorerPlan(None, time.monotonic())    # flying to the Desktop to open the folder
        self.say("Hold on, let me open your messy folder.", secs=2.5)

        def work():
            try:
                job = ExplorerTidy(demo)
                job = "empty" if not job.run.moves else job if job.open() else None
            except Cancelled:
                job = "cancelled"
            except Exception:
                job = None                                 # no Explorer / no UI Automation
            self.explorer_ready.emit(job, autorun)
        threading.Thread(target=work, daemon=True).start()

    def _explorer_opened(self, job, autorun):
        if isinstance(self.plan, ExplorerPlan) and self.plan.job is None:
            self.plan = None                               # done opening
        if job == "cancelled":
            self.say("Okay, okay, you're busy.")
            self.next_haunt = time.monotonic() + 8
            return
        if job == "empty":
            self.say("Nothing to tidy. Your files are already sorted.")
            return
        if job is None:
            self.say("I couldn't open your ClutterghastDemo folder in Explorer.")
            return
        self.explorer = job
        if autorun:
            self._explorer_start()
            return
        self.board_armed = time.monotonic() + 60
        self.say(f"Look at this mess: {job.run.left} files. Press Ctrl+Alt+T again and I'll sort them.",
                 voice=True)

    def _explorer_start(self):
        job, self.explorer, self.board_armed = self.explorer, None, 0.0
        if self.plan or not job:
            return
        self.plan = ExplorerPlan(job, time.monotonic())
        self.say("Watch this. Yank the mouse to stop me.", secs=2.5)
        p = self.plan

        def work():
            try:
                p.result = job.tidy_all(on_step=lambda n: self.sound.sfx("points", 0.25))
            finally:
                p.finished = True
        threading.Thread(target=work, daemon=True).start()

    def _run_explorer(self, now, c):
        p = self.plan
        if p.finished:
            n, cancelled = p.result
            self.plan = None
            if cancelled:
                self.say(f"Okay, okay, you're back. I sorted {n}. Ctrl+Alt+U undoes it.")
                self.next_haunt = now + 8
            else:
                self.anim = ("celebrate", now, 2.0)
                self.sound.sfx("cleanse", 0.7)
                self.say(f"All tidy! I sorted {n} files. Ctrl+Alt+U to undo.", voice=True)
            return
        tx, ty = c[0], c[1] + self.size * 1.05               # dangle from the cursor while it drags
        k = 1.0 if p.job else 0.18                           # opening: swoop in first, then hold on
        self.gpos = QPointF(self.gpos.x() + (tx - self.gpos.x()) * k, self.gpos.y() + (ty - self.gpos.y()) * k)

    def _board_preview(self, autorun):
        if not self._board_open():
            return
        if autorun:
            self._board_start()
            return
        self.board.prompt = "Press Ctrl+Alt+T again to let me tidy"
        self.board_armed = time.monotonic() + 60
        self.say(f"Look at this mess: {self.board_run.left} files. Press Ctrl+Alt+T again and I'll sort them.",
                 voice=True)

    def _board_open(self):
        if self.board:
            return True
        try:
            self.board_run, self.board = open_board(self.cfg.demo_dir)
        except tidy.TidyError as e:
            self.say(str(e))
            return False
        if not self.board:
            self.say("Nothing to tidy. Your files are already sorted.")
            return False
        self.board.show()
        self.raise_()                     # your ghost stays above the board
        return True

    def _board_start(self):
        if not self._board_open():
            return
        self.board.prompt = ""
        self.board_armed = 0.0
        c = QCursor.pos()
        self.plan = BoardPlan(self.board.items_global(), (c.x(), c.y()), time.monotonic())
        self.plan_began, self.last_set = True, None
        self.say("Watch this.", secs=1.5)

    def _board_close(self, delay_ms=0):
        b, self.board, self.board_run = self.board, None, None
        if b:
            QTimer.singleShot(delay_ms, b.close)

    def _board_stop(self):
        moved = len(self.board_run.done) if self.board_run else 0
        self.plan = None
        self._board_close(1200)
        self.say(f"Okay, okay, you're back. I sorted {moved}. Ctrl+Alt+U undoes it.")
        self.next_haunt = time.monotonic() + 8

    def _run_board(self, now, c):
        p = self.plan
        tgt = p.cursor_target(now)
        if tgt:
            if self.last_set and user_broke(self.last_set, c):
                self._board_stop()
                return
            QCursor.setPos(int(tgt[0]), int(tgt[1]))
            self.last_set = (int(tgt[0]), int(tgt[1]))
        for name in p.poll(now):
            if self.board_run:
                self.board_run.step(name)
            if self.board:
                self.board.drop(name)
            self.sound.sfx("points", 0.25)
        ph = p.phase(now)
        if self.board:
            self.board.set_state(p.holding(now), tgt)
            self.board.finished = ph in ("outro", "done")
        if ph == "outro" and not getattr(p, "cheered", False):
            p.cheered = True
            self.anim = ("celebrate", now, 2.0)
            self.sound.sfx("cleanse", 0.7)
        if ph == "done":
            n = len(self.board_run.done) if self.board_run else 0
            self.plan = None
            self._board_close()
            self.say(f"All tidy! I sorted {n} files. Ctrl+Alt+U to undo.", voice=True)
            return
        cx, cy = tgt if tgt else c
        self.gpos = QPointF(cx, cy + self.size * 1.05)    # dangle from the cursor while carrying

    def _run_plan(self, now, c):
        p = self.plan
        if isinstance(p, BoardPlan):
            self._run_board(now, c)
            return
        if isinstance(p, ExplorerPlan):
            self._run_explorer(now, c)
            return
        ph = p.phase(now)
        if ph == "grab" and not getattr(p, "grumbled", False):
            p.grumbled = True
            self.sound.sfx("grumble")
        if ph in ("drag", "trace"):
            if not self.plan_began:
                (p.begin_drag if ph == "drag" else p.begin_trace)(c)
                self.plan_began = True
                self.sound.sfx("swoop" if ph == "drag" else "chime")
            elif self.last_set and user_broke(self.last_set, c):
                self._end_plan(now, broke=True)          # you fought it off
                return
            tx, ty = p.cursor_target(now)
            QCursor.setPos(int(tx), int(ty))
            self.last_set = (int(tx), int(ty))
            if ph == "trace":
                self.trail.append((tx, ty, now))
        elif ph == "done":
            self._end_plan(now)
            return
        gx, gy = p.ghost_pos(now, c)
        if ph in ("grab", "drag", "take", "trace"):     # dangle from the cursor tip
            gy = gy + self.size * 1.05
        self.gpos = QPointF(gx, gy)

    def _away_visit(self):
        """You're away and your desk is tidy: grab the cursor and go sort the demo folder for real."""
        pts = self.points_since(self.away_since) if (self.points_since and self.away_since) else 0
        try:
            messy = bool(tidy.TidyRun(self.cfg.demo_dir).moves)
        except tidy.TidyError:
            messy = False
        if not messy:
            self.anim = ("celebrate", time.monotonic(), 2.2)
            self.say(f"While you were away you earned {pts} points." if pts else "Your desk stayed tidy.",
                     voice=True)
            return
        self.sound.sfx("swoop")
        self._explorer_open(autorun=True)
        self.say(f"You earned {pts} points while away. Now let me tidy your files." if pts
                 else "You've been away... let me tidy your files.", secs=3, voice=True)

    def _gift_and_tidy(self):
        """End of a good visit: tell you what you earned, then tidy the demo folder if it needs it."""
        pts = self.points_since(self.away_since) if (self.points_since and self.away_since) else 0
        self.anim = ("celebrate", time.monotonic(), 2.2)
        self.pops.append(("\u2665", time.monotonic()))
        self.say(f"While you were away you earned {pts} points. Have a heart." if pts
                 else "Your desk stayed tidy. Have a heart.", voice=True)

        def tidy_while_away():                            # then carry the mess into folders
            if self.plan or self.level > 2 or idle_seconds() < 3:
                return
            try:
                if tidy.TidyRun(self.cfg.demo_dir).moves:
                    self._explorer_open(autorun=True)
            except tidy.TidyError:
                pass
        QTimer.singleShot(3000, tidy_while_away)

    def _end_plan(self, now, broke=False):
        tug = self.plan.tug
        heart = isinstance(self.plan, HeartPlan)
        self.plan = None
        if heart and not broke:
            self._gift_and_tidy()
            return
        if broke:
            self.hit_until = now + 0.8
            self.say("Ow! Fine, keep your cursor.")
        elif not tug:
            self.say(random.choice(["Hehehe.", "Mine for a second!", "Tidy up and I'll stop."]))
        lo, hi = (15, 25) if self.level == 4 else (10, 20)
        self.next_haunt = now + random.uniform(lo, hi)

    # ------------------------------------------------------------ drawing
    def _anim(self, now):
        if now < self.hit_until:
            return "hit"
        ph = self.plan.phase(now) if self.plan else None
        if isinstance(self.plan, ExplorerPlan) or ph in ("drag", "trace", "take", "carry", "intro"):
            return "drag"                                # dangling sway while it has your cursor
        if ph in ("lock", "swoop", "grab"):
            return "attack"
        if self.level == 3 and int(now / 4) % 3 == 0:
            return "faint"                               # sulking flop
        return "idle"

    def _frame(self, now):
        name = self._anim(now)
        fr = self.anims.get(name) or self.anims["idle"]
        fps = 6 if name in ("drag", "attack") else 3
        return fr[int(now * fps) % len(fr)]

    def paintEvent(self, _):
        now = time.monotonic()
        SIZE = self.size
        HOVER_PX = self.size
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.gpos.x() - self.x()
        cy = self.gpos.y() - self.y()
        lvl = self.level
        # mood
        if self.plan:
            pass                                         # held / flying: no idle bob
        elif lvl <= 2:
            cy += math.sin(now * 2.2) * 4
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
                    self.anims, self.swap_to = self.swap_to, None
        elif kind:
            if self.swap_to:
                self.anims, self.swap_to = self.swap_to, None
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
        frame = self._frame(now)
        grow = min(1.4, max(0.8, frame.width() / 46))   # stage 3 art is bigger than stage 1: keep that
        w, h = SIZE * sx * grow, SIZE * sy * grow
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
        fx, f0, fd = self.fx                             # evolve / lost-soul effect sheet
        if fx and now - f0 < fd:
            fpx = fx[min(len(fx) - 1, int((now - f0) / fd * len(fx)))]
            s = SIZE * 2.2
            p.drawPixmap(QRectF(cx - s / 2, cy - SIZE / 2 - s / 2, s, s), fpx, QRectF(fpx.rect()))
        if kind == "celebrate" and t < 1:
            rnd = random.Random(int(t0 * 1000))
            for i in range(18):
                a = rnd.uniform(0, math.tau)
                r = 30 + t * rnd.uniform(60, 120)
                p.setBrush(QColor(rnd.choice([MOSS, TEAL, WISP, AMBER])))
                p.drawEllipse(QPointF(cx + math.cos(a) * r, cy - SIZE / 2 + math.sin(a) * r), 3, 3)
        # heart sparkle trail
        self.trail = [(x, y, t1) for x, y, t1 in self.trail if now - t1 < 1.6]
        for x, y, t1 in self.trail:
            p.setOpacity(max(0.0, 1 - (now - t1) / 1.6))
            p.setBrush(QColor(HEX if int(t1 * 20) % 3 == 0 else MOSS))
            p.drawEllipse(QPointF(x - self.x(), y - self.y()), 2.5, 2.5)
        p.setOpacity(1.0)
        # +XP pops
        self.pops = [(s, t1) for s, t1 in self.pops if now - t1 < 1.4]
        p.setFont(pixel(10))
        for i, (s, t1) in enumerate(self.pops):
            a = (now - t1) / 1.4
            p.setOpacity(1 - a)
            p.setPen(QColor(MOSS))
            p.drawText(QPointF(cx + SIZE * 0.4, cy - SIZE * 0.6 - a * 40 - i * 18), s)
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
        f = sans(11)
        p.setFont(f)
        # QFontMetricsF, not p.boundingRect: the latter comes back empty inside a widget paintEvent
        r = QFontMetricsF(f).boundingRect(QRectF(0, 0, 240, 200), int(Qt.TextFlag.TextWordWrap), text)
        box = QRectF(cx - r.width() / 2 - 12, bottom - r.height() - 16, r.width() + 24, r.height() + 14)
        box.moveLeft(max(4, min(box.left(), W - box.width() - 4)))
        p.setPen(Qt.PenStyle.NoPen)                        # Ghost Duel's paper note, with its hard shadow
        p.setBrush(QColor(0, 0, 0, 110))
        p.drawRoundedRect(box.translated(0, 4), 8, 8)
        p.setBrush(QColor(PAPER))
        p.setPen(QPen(QColor(PAPER_EDGE), 2))
        p.drawRoundedRect(box, 8, 8)
        p.setPen(QColor(INK))
        p.drawText(box.adjusted(12, 7, -12, -7), int(Qt.TextFlag.TextWordWrap), text)

    def _card(self, p, cx, bottom):
        g = self.ghost or {}
        name = g.get("name") or "Your ghost"
        sub = f"Lv {g.get('level', 1)}  ·  {g.get('species', 'not linked')}" if g else "Link your desk to meet me"
        box = QRectF(cx - 95, bottom - 62, 190, 56)
        box.moveLeft(max(4, min(box.left(), W - box.width() - 4)))
        bg = QColor(PANEL)
        bg.setAlpha(240)
        p.setBrush(bg)
        p.setPen(QPen(QColor(LINE), 1.5))
        p.drawRoundedRect(box, 12, 12)
        p.setPen(QColor(WISP))
        p.setFont(pixel(8))
        p.drawText(QPointF(box.left() + 12, box.top() + 20), name)
        p.setPen(QColor(MUTED))
        p.setFont(sans(8, QFont.Weight.DemiBold))
        p.drawText(QPointF(box.left() + 12, box.top() + 34), sub)
        bar = QRectF(box.left() + 12, box.top() + 42, box.width() - 24, 5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 30))
        p.drawRoundedRect(bar, 2, 2)
        grad = QLinearGradient(bar.topLeft(), bar.topRight())
        grad.setColorAt(0, QColor(TEAL))
        grad.setColorAt(1, QColor(MOSS))
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(bar.left(), bar.top(), bar.width() * xp_frac(g), 5), 2, 2)
