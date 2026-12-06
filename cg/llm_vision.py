"""Desk mess score from a vision LLM: one webcam frame in, a 0-100 score out. Runs in the background.

Local Ollama (qwen2.5vl:3b, free, on the GPU) when it's running; Claude when an API key is set instead."""
import base64
import json
import os
import re
import threading
import time

import cv2

MODEL = "claude-opus-5-5"
LOCAL = "qwen2.5vl:3b"
OLLAMA = "http://127.0.0.1:11434"
EVERY = 3.0                      # seconds between calls; the ghost reads the last score in between
PROMPT = ("This is a webcam photo of someone's desk. Rate how messy the desk is from 0 to 100. "
          "0 = clear desk surface. 100 = covered in clutter. Count tissues, paper, wrappers, cups, "
          "bottles, food, cables, clothes. A laptop, keyboard, mouse, monitor or the person's hands "
          "are NOT clutter. Reply with JSON only: {\"score\": <int>, \"items\": [<short names>]}")


KEY_FILE = os.path.join(os.path.dirname(__file__), "..", "data", "anthropic_key.txt")   # data/ is gitignored


def _local():
    import urllib.request
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=1) as r:
            return any(m["name"].startswith(LOCAL) for m in json.load(r)["models"])
    except Exception:
        return False


def available():
    if os.environ.get("CG_LLM") != "1":         # opt-in: on this laptop the local model runs on CPU, ~10 s/frame
        return False
    if _local():
        return True
    if not os.environ.get("ANTHROPIC_API_KEY") and os.path.isfile(KEY_FILE):
        os.environ["ANTHROPIC_API_KEY"] = open(KEY_FILE, encoding="utf-8").read().strip()
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def parse(text):
    """'{"score": 72, ...}' (maybe wrapped in prose) -> 72.0, clamped. None if no score."""
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return float(max(0, min(100, json.loads(m.group(0))["score"])))
    except (AttributeError, ValueError, KeyError, TypeError):
        return None


class Scorer:
    """feed(frame) is cheap; a worker thread sends the newest frame to Claude every EVERY seconds."""

    def __init__(self):
        self.local = _local()
        if not self.local:
            import anthropic
            self.client = anthropic.Anthropic()
        self.frame, self.score, self.items, self.error = None, None, [], None
        self.lock = threading.Lock()
        threading.Thread(target=self._run, daemon=True).start()

    def feed(self, frame):
        with self.lock:
            self.frame = frame

    def _run(self):
        while True:
            with self.lock:
                frame, self.frame = self.frame, None
            if frame is None:
                time.sleep(0.2)
                continue
            t = time.time()
            try:
                self.score, self.items = self._ask(frame)
                self.error = None
            except Exception as e:                       # network, auth, refusal: keep the last score
                self.error = str(e)[:120]
            time.sleep(max(0.0, EVERY - (time.time() - t)))

    def _ask(self, frame):
        small = cv2.resize(frame, (512, int(512 * frame.shape[0] / frame.shape[1])))
        jpg = base64.standard_b64encode(cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 80])[1]).decode()
        if self.local:
            text = self._ask_local(jpg)
        else:
            text = self._ask_claude(jpg)
        score = parse(text)
        if score is None:
            raise RuntimeError(f"no score in: {text[:80]}")
        m = re.search(r"\{.*\}", text, re.S)
        return score, json.loads(m.group(0)).get("items", [])

    def _ask_local(self, jpg):
        import urllib.request
        body = json.dumps({"model": LOCAL, "prompt": PROMPT, "images": [jpg], "stream": False,
                           "format": "json", "options": {"temperature": 0, "num_ctx": 2048}, "keep_alive": "30m"}).encode()
        req = urllib.request.Request(OLLAMA + "/api/generate", body, {"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.load(r)["response"]

    def _ask_claude(self, jpg):
        r = self.client.beta.messages.create(
            model=MODEL, max_tokens=1024, output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": jpg}},
                {"type": "text", "text": PROMPT}]}])
        if r.stop_reason == "refusal":
            raise RuntimeError("refused")
        return "".join(b.text for b in r.content if b.type == "text")


if __name__ == "__main__":
    assert parse('{"score": 72, "items": ["tissue"]}') == 72.0
    assert parse('Sure: {"score": 140}') == 100.0
    assert parse("no idea") is None
    print("ok")
