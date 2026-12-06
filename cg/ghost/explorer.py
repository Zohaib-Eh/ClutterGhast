"""Your ghost tidies the demo folder in a real Explorer window, dragging each file into its folder.

Scope: ONLY the marked demo folder (tidy._check). Real mouse presses happen only when all guards pass:
  1. the foreground window is the Explorer window we opened on the demo folder,
  2. the item under the cursor is exactly the file we mean,
  3. the target folder has no file of that name (no "replace?" prompt).
Otherwise that file is moved without clicks (tidy.TidyRun.step). Yanking the mouse cancels (Esc, then release).
Coordinates here are physical pixels (Qt makes the process DPI aware; UI Automation reports physical).
"""
import atexit
import ctypes
import os
import subprocess
import time

from cg import tidy

user32 = ctypes.windll.user32 if os.name == "nt" else None
if user32:                         # physical pixels everywhere, same as UI Automation (no-op if Qt did it)
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass


def _log(why):
    import sys
    print(f"[explorer] {why}", file=sys.stderr, flush=True)
LEFTDOWN, LEFTUP = 0x0002, 0x0004
VK_ESCAPE, KEYUP = 0x1B, 0x0002
BREAK_PX = 30          # physical px the user must move against us to cancel (we re-set it every 16 ms)


_holding = [False]                 # a mouse button is down on our behalf


@atexit.register
def _release():                    # never leave the button stuck down (Ctrl+Alt+Q mid-drag)
    if _holding[0]:
        user32.mouse_event(LEFTUP, 0, 0, 0, 0)


class Cancelled(Exception):
    pass


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def cursor():
    p = POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def stems(name):
    return {name, os.path.splitext(name)[0]}


class ExplorerTidy:
    def __init__(self, demo_dir, say=lambda t: None):
        self.run = tidy.TidyRun(demo_dir)          # refuses folders without the marker
        self.dir = self.run.dir
        self.say = say
        self.win = None
        self.hwnd = None
        self.last = None
        self.cancelled = False
        self.real_drags = 0
        self.stop = False                          # set from the ghost (hidden, calm, quit)

    # ------------------------------------------------------------ window
    def open(self):
        """Open (or reuse) an Explorer window on the demo folder, centred, medium icons. -> bool"""
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            return self._open(auto)

    def _open(self, auto):
        """Like a person would: go to the Desktop, double-click the ClutterghastDemo shortcut."""
        for b in tidy.BUCKETS.keys() | {"Other"}:
            os.makedirs(os.path.join(self.dir, b), exist_ok=True)   # drop targets visible from the start
        title = os.path.basename(self.dir)
        for w in auto.GetRootControl().GetChildren():                # start from a fresh window
            if w.ClassName == "CabinetWClass" and w.Name.split(" - ")[0] == title:
                user32.PostMessageW(w.NativeWindowHandle, 0x0010, 0, 0)   # WM_CLOSE: demo folder only
        icon = self._desktop_icon(auto, title)
        if icon is None:
            return _log("no desktop icon") or False
        if not self._visible(icon):
            self._show_desktop()
            time.sleep(0.8)
        if not self._visible(icon):
            return _log(f"desktop icon at {icon} still covered") or False
        self._glide(icon, 0.7)
        time.sleep(0.25)
        if not self._is_item(auto, title, desktop=True):
            return _log("cursor not on the ClutterghastDemo icon") or False
        for _ in range(2):                                           # double-click: open it
            user32.mouse_event(LEFTDOWN, 0, 0, 0, 0)
            user32.mouse_event(LEFTUP, 0, 0, 0, 0)
            time.sleep(0.06)
        win = None
        for _ in range(40):
            time.sleep(0.15)
            win = self._find(auto, title)
            if win:
                break
        if not win:
            return _log("Explorer window never appeared") or False
        self.win, self.hwnd = win, win.NativeWindowHandle
        sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        w, h = int(sw * 0.62), int(sh * 0.66)
        time.sleep(0.4)
        user32.ShowWindow(self.hwnd, 9)                              # restore
        user32.SetWindowPos(self.hwnd, 0, (sw - w) // 2, int(sh * 0.1), w, h, 0x0040)
        time.sleep(0.3)
        if self._is_front():                                         # Ctrl+Shift+3: medium icons
            for vk, up in ((0x11, 0), (0x10, 0), (0x33, 0), (0x33, KEYUP), (0x10, KEYUP), (0x11, KEYUP)):
                user32.keybd_event(vk, 0, up, 0)
        time.sleep(0.6)
        return True

    def _desktop_icon(self, auto, title):
        """Make sure the Desktop has a ClutterghastDemo shortcut; -> its icon centre or None."""
        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(0, 0x10, 0, 0, buf)  # CSIDL_DESKTOPDIRECTORY (OneDrive too)
        lnk = os.path.join(buf.value, title + ".lnk")
        if not os.path.exists(lnk):
            ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
                  f"$s.TargetPath='{self.dir}';$s.Save()")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], timeout=15,
                           creationflags=0x08000000)
            time.sleep(1.5)                                          # let the Desktop show it
        for _ in range(10):
            it = self._desktop_item(auto, title)
            if it:
                r = it.BoundingRectangle
                return (r.left + r.width() // 2, r.top + int(r.height() * 0.35))
            time.sleep(0.3)
        return None

    @staticmethod
    def _desktop_item(auto, title):
        for top in auto.GetRootControl().GetChildren():
            if top.ClassName not in ("Progman", "WorkerW"):
                continue
            it = top.ListItemControl(searchDepth=4, Name=title)
            if it.Exists(0.2):
                return it
        return None

    @staticmethod
    def _desktop_hwnd(hwnd):
        root = user32.GetAncestor(hwnd, 2)                          # GA_ROOT
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(root, cls, 64)
        return cls.value in ("Progman", "WorkerW")

    def _visible(self, pt):
        """Is the Desktop itself (not a window) under this point?"""
        return self._desktop_hwnd(user32.WindowFromPoint(POINT(*pt)))

    def _show_desktop(self):
        """Fly to the bottom-right corner of the taskbar and click 'Show desktop'."""
        sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        corner = (sw - 2, sh - 10)
        hwnd = user32.WindowFromPoint(POINT(*corner))
        root = user32.GetAncestor(hwnd, 2)
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(root, cls, 64)
        self._glide(corner, 0.8)
        if cls.value == "Shell_TrayWnd":                             # only ever click the taskbar there
            time.sleep(0.2)
            user32.mouse_event(LEFTDOWN, 0, 0, 0, 0)
            user32.mouse_event(LEFTUP, 0, 0, 0, 0)

    def _is_item(self, auto, name, desktop=False):
        x, y = cursor()
        c = auto.ControlFromPoint(x, y)
        for _ in range(3):                         # the label text sits inside the list item
            if c is None:
                return False
            if c.ControlTypeName == "ListItemControl":
                h = user32.WindowFromPoint(POINT(x, y))
                ok = self._desktop_hwnd(h) if desktop else user32.GetAncestor(h, 2) == self.hwnd
                return ok and c.Name in stems(name)
            c = c.GetParentControl()
        return False

    @staticmethod
    def _find(auto, title):
        for w in auto.GetRootControl().GetChildren():
            if w.ClassName == "CabinetWClass" and w.Name.split(" - ")[0] == title:
                return w
        return None

    def _front(self):
        try:
            self.win.SetActive()
        except Exception:
            pass
        user32.SetForegroundWindow(self.hwnd)

    def _is_front(self):
        return user32.GetForegroundWindow() == self.hwnd

    def items(self):
        """{name: (cx, cy)} for every icon visible in the window."""
        lst = self.win.ListControl(searchDepth=14, Name="Items View")
        out = {}
        if not lst.Exists(1):
            return out
        for it in lst.GetChildren():
            if it.ControlTypeName != "ListItemControl":
                continue
            r = it.BoundingRectangle
            if r.width() > 0 and r.height() > 0:
                out[it.Name] = (r.left + r.width() // 2, r.top + int(r.height() * 0.4))
        return out

    # ------------------------------------------------------------ motion
    def _check_user(self):
        if self.stop or user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000:     # Esc always stops it
            raise Cancelled()
        if self.last:
            x, y = cursor()
            if abs(x - self.last[0]) + abs(y - self.last[1]) > BREAK_PX:
                raise Cancelled()

    def _glide(self, to, secs, steps=None):
        x0, y0 = cursor() if not self.last else self.last
        steps = steps or max(8, int(secs * 60))
        for i in range(1, steps + 1):
            self._check_user()
            t = i / steps
            t = t * t * (3 - 2 * t)
            x, y = int(x0 + (to[0] - x0) * t), int(y0 + (to[1] - y0) * t)
            user32.SetCursorPos(x, y)
            self.last = (x, y)
            time.sleep(secs / steps)

    def _under_cursor_is(self, name):
        import uiautomation as auto
        return self._is_item(auto, name)

    def _drag(self, name, src, dst):
        """Real drag-and-drop, only if every guard passes. -> True if Explorer moved it."""
        if not self._is_front():
            self._front()
            time.sleep(0.15)
        bucket = dict(self.run.moves)[name].split(os.sep)[0]
        if not self._is_front() or not self._under_cursor_is(name) \
                or os.path.exists(os.path.join(self.dir, bucket, name)):
            return False
        user32.mouse_event(LEFTDOWN, 0, 0, 0, 0)
        _holding[0] = True
        try:
            self._glide((src[0] + 12, src[1] + 8), 0.12, steps=6)   # past the drag threshold
            self._glide(dst, 0.45)
            time.sleep(0.25)                                           # let Explorer highlight the folder
        except Cancelled:
            user32.keybd_event(VK_ESCAPE, 0, 0, 0)                     # cancel the drag, drop nothing
            user32.keybd_event(VK_ESCAPE, 0, KEYUP, 0)
            user32.mouse_event(LEFTUP, 0, 0, 0, 0)
            _holding[0] = False
            raise
        user32.mouse_event(LEFTUP, 0, 0, 0, 0)
        _holding[0] = False
        moved = os.path.join(self.dir, bucket, name)
        for _ in range(15):
            if os.path.exists(moved) and not os.path.exists(os.path.join(self.dir, name)):
                self.run.record(name, os.path.join(bucket, name))
                self.real_drags += 1
                return True
            time.sleep(0.1)
        return False

    # ------------------------------------------------------------ the show
    def tidy_all(self, on_step=lambda name: None):
        """Carry every loose file into its folder. -> (moved, cancelled)"""
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():      # COM is per thread: re-find the window here
            self.win = auto.ControlFromHandle(self.hwnd)
            self._front()
            return self._tidy_all(on_step)

    def _tidy_all(self, on_step):
        try:
            for name, rel in self.run.moves:
                if not os.path.isfile(os.path.join(self.dir, name)):
                    continue
                bucket = rel.split(os.sep)[0]
                try:
                    pos = self.items()
                    src = next((pos[k] for k in stems(name) if k in pos), None)
                    dst = pos.get(bucket)
                    if src and dst:
                        self._glide(src, 0.3)
                        time.sleep(0.08)
                        if not self._drag(name, src, dst):
                            self._glide(dst, 0.35)                     # puppet: no clicks
                    if os.path.isfile(os.path.join(self.dir, name)):
                        self.run.step(name)                            # Explorer didn't: move it ourselves
                except Cancelled:
                    raise
                except Exception:                                      # UI Automation hiccup: plain move
                    self.run.step(name)
                on_step(name)
        except Cancelled:
            self.cancelled = True
        return len(self.run.done), self.cancelled
