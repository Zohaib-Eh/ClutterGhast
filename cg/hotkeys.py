"""Global hotkeys via pynput (a low-level keyboard hook: no admin rights needed on Windows)."""

KEYS = {
    "<ctrl>+<alt>+q": "quit",
    "<ctrl>+<alt>+t": "tidy",            # first press: preview, second press: do it
    "<ctrl>+<alt>+u": "undo",
    "<ctrl>+<alt>+m": "mode",            # camera <-> mock, mid-demo
    "<ctrl>+<alt>+c": "calm",            # haunting off/on
    "<ctrl>+<alt>+d": "show",            # hide/show your ghost
    "<ctrl>+<alt>+<space>": "status",
    "<ctrl>+<alt>+<shift>+b": "boost",   # hidden: force a cleanse (unlock on cue)
    **{f"<ctrl>+<alt>+{n}": f"mess{n}" for n in range(6)},   # mock mode: jump to haunt level n
}


def start(emit):
    """emit(name) is called from the hook thread; marshal to the Qt thread yourself."""
    try:
        from pynput import keyboard
    except Exception as e:
        print(f"[clutterghast] hotkeys off ({e})")
        return None
    h = keyboard.GlobalHotKeys({combo: (lambda n=name: emit(n)) for combo, name in KEYS.items()})
    h.daemon = True
    h.start()
    return h
