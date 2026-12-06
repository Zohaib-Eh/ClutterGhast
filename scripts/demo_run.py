"""Scripted, recorded Clutterghast demo. Your ghost cues you (bubble + voice) when to clutter and clean.

Run with Clutterghast already running (camera mode):  python scripts/demo_run.py
Simulated mess level instead (Clutterghast --mock):    python scripts/demo_run.py --mock
Recording: ~/Videos/clutterghast-demo.mp4 (screen + the app's own sound, speakers can stay muted).
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cg import tidy                    # noqa: E402
from cg.webgame import app_window      # noqa: E402

DESK, GHOST, GAME = "http://127.0.0.1:8000", "http://127.0.0.1:8765", "http://127.0.0.1:8787"
OUT = os.path.join(os.path.expanduser("~"), "Videos", "clutterghast-demo.mp4")
DEMO = os.path.expanduser("~/ClutterghastDemo")
VIDEO, AUDIO = OUT.replace(".mp4", "-video.mp4"), OUT.replace(".mp4", "-audio.wav")
LOOSE = 0                               # 0 = every demo file loose: properly cluttered (~70 s to tidy)


def post(url, body=None):
    req = urllib.request.Request(url, json.dumps(body or {}).encode(), {"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read() or b"{}")


def state():
    import asyncio
    import websockets

    async def one():
        async with websockets.connect(DESK.replace("http", "ws") + "/ws") as w:
            while True:
                s = json.loads(await w.recv()).get("state")
                if s:
                    return s
    return asyncio.run(one())


def cue(text, wait=0.0):
    print(f"[{time.strftime('%H:%M:%S')}] GHOST: {text}", flush=True)
    post(GHOST + "/say", {"text": text})
    time.sleep(wait)


def wait_until(pred, timeout, label):
    t = time.time()
    while time.time() - t < timeout:
        s = state()
        if pred(s):
            print(f"   ok: {label} (score {s['score']}, level {s['level']})", flush=True)
            return True
        time.sleep(1)
    print(f"   timeout waiting for {label}", flush=True)
    return False


def messy_folder():
    while tidy.undo(DEMO)["restored"]:
        pass
    tidy.make_demo(DEMO)
    for b in list(tidy.BUCKETS) + ["Other"]:           # anything already sorted goes back on the pile
        d = os.path.join(DEMO, b)
        if os.path.isdir(d):
            for n in os.listdir(d):
                os.replace(os.path.join(d, n), tidy._free(os.path.join(DEMO, n)))
    if LOOSE:                                          # optionally pre-sort all but LOOSE files
        run = tidy.TidyRun(DEMO)
        for name, _ in run.moves[LOOSE:]:
            run.step(name)
        os.remove(os.path.join(DEMO, tidy.UNDO))
    n = len(tidy.TidyRun(DEMO).moves)
    print(f"ClutterghastDemo: {n} loose files", flush=True)
    return n


class Loopback:
    """Record what the PC plays (WASAPI loopback): the app's own sound, even with speakers muted."""

    def __init__(self, path):
        import threading
        import wave
        import pyaudiowpatch as pa
        self.p = pa.PyAudio()
        spk = self.p.get_device_info_by_index(self.p.get_host_api_info_by_type(pa.paWASAPI)["defaultOutputDevice"])
        dev = next(d for d in self.p.get_loopback_device_info_generator() if spk["name"] in d["name"])
        self.ch, self.rate = dev["maxInputChannels"], int(dev["defaultSampleRate"])
        self.stream = self.p.open(format=pa.paInt16, channels=self.ch, rate=self.rate, input=True,
                                  input_device_index=dev["index"], frames_per_buffer=1024)
        self.wav = wave.open(path, "wb")
        self.wav.setnchannels(self.ch)
        self.wav.setsampwidth(2)
        self.wav.setframerate(self.rate)
        self.alive = True
        self.t = threading.Thread(target=self._run, daemon=True)
        self.t.start()

    def _run(self):
        while self.alive:
            self.wav.writeframes(self.stream.read(1024, exception_on_overflow=False))

    def stop(self):
        self.alive = False
        self.t.join(3)
        self.stream.close()
        self.wav.close()
        self.p.terminate()


MOCK = "--mock" in sys.argv          # simulated mess level (run Clutterghast with --mock too)


def mess(v):
    post(DESK + "/api/mock_score", {"score": v})


def main():
    cue("Getting ready...")                 # first thing: the script is in charge, no tidying on its own
    loose = messy_folder()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    audio = Loopback(AUDIO)
    rec = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "gdigrab", "-framerate", "30",
                            "-draw_mouse", "1", "-i", "desktop", "-vf", "scale=1920:-2",
                            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", VIDEO],
                           stdin=subprocess.PIPE)
    try:
        app_window(DESK, "1500,1000")
        time.sleep(3)
        cue("Hi, I'm Boo Boo. I live on your desk. Keep it tidy and I'm happy.", 5)
        if MOCK:
            mess(5)
            cue("Your desk is tidy. I'm calm.", 5)
            cue("Now make a MESS. Tissues, cups, paper, everything!", 2)
            for v in (30, 50, 70, 88):                   # simulated mess level rising
                mess(v)
                time.sleep(2)
        else:
            cue("Desk clean? Hands off it, I'm taking a picture.", 3)
            post(DESK + "/api/calibrate")
            cue("Got it. That's your clean desk.", 4)
            cue("Now make a MESS. Tissues, cups, paper, everything!", 2)
        wait_until(lambda s: s["level"] >= 4, 60, "desk is messy")
        cue("Now go back to work. Grab your mouse.", 2)
        time.sleep(20)                                   # haunt: the ghost drags your cursor around

        cue("Okay, okay! Clean it all up. Fast!", 2)
        if MOCK:
            mess(5)
        wait_until(lambda s: s["level"] <= 2, 60, "desk is clean again")
        time.sleep(6)                                    # cleanse points land and sync
        app_window(f"{GAME}/", "1500,1000")
        cue("Look, my points went up in Ghost Duel.", 8)

        cue("Hands off the mouse now. I'll tidy your files.", 4)
        post(GHOST + "/hotkey", {"name": "tidy"})
        time.sleep(14)                                   # flies to the Desktop, opens the folder
        post(GHOST + "/hotkey", {"name": "tidy"})
        t = time.time()                                  # done when no loose files are left
        while time.time() - t < loose * 2.0 + 20 and tidy.TidyRun(DEMO).moves:
            time.sleep(2)
        time.sleep(2)
        cue("All tidy. Thanks for keeping our desk clean!", 5)
    finally:
        rec.communicate(b"q", timeout=30)
        audio.stop()
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", VIDEO, "-i", AUDIO, "-c:v", "copy",
                        "-c:a", "aac", "-shortest", OUT], check=False)
        print(f"Recording: {OUT}")


if __name__ == "__main__":
    main()
