"""Generate Clutterghast's sound effects with Mirelo, once, into static/sfx/ (committed, so the demo is offline).

    set MIRELO_API_KEY=...        (never commit it)
    python scripts/gen_sfx.py     # skips clips that already exist; --force to redo

API: POST /v3/text-to-sfx/generations {model, duration_ms, input:{prompt}, output:{format}}
-> job; poll urls.self until status succeeded; audio at result.output.variants[0].files.audio.url
"""
import os
import sys
import time

import httpx

API = "https://api.mirelo.ai/v3/text-to-sfx/generations"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "sfx")

CLIPS = {  # name: (seconds, prompt)
    "ambient_calm": (3.0, "soft calm ambient room tone with a gentle airy shimmer, peaceful, seamless loop"),
    "ambient_grumpy": (3.0, "low uneasy ambient drone with faint creaks and distant wind, slightly ominous, seamless loop"),
    "ambient_haunt": (3.0, "dark haunted house ambience, deep rumbling drone, ghostly moans far away, seamless loop"),
    "flicker": (1.0, "electric light bulb flickering and buzzing, short crackle"),
    "whisper": (2.0, "creepy ghostly whisper, breathy, unintelligible, close to the ear"),
    "sting": (1.5, "horror jump scare sting, sharp dissonant orchestral hit with reverb"),
    "grumble": (1.5, "small cartoon ghost grumbling annoyed, low muttering moan"),
    "swoop": (1.0, "fast ghostly whoosh swooping past, airy swish"),
    "chime": (1.5, "gentle calm magical chime, soft bell, positive"),
    "cleanse": (3.0, "short triumphant magical fanfare with sparkles and a bright chime, cleansing, uplifting"),
    "points": (1.0, "quick bright coin pickup chime, game reward blip"),
    "lost_soul": (3.0, "mystical discovery jingle, ethereal choir swell and sparkling harp, a lost spirit found"),
}


def generate(client, name, secs, prompt):
    r = client.post(API, params={"wait": 25}, json={
        "model": "sfx-2.0", "duration_ms": int(secs * 1000),
        "input": {"prompt": prompt}, "output": {"format": "mp3_192"}},
        headers={"Idempotency-Key": f"clutterghast-{name}-v1"})
    if r.status_code == 429:
        time.sleep(float(r.headers.get("Retry-After", 5)))
        return generate(client, name, secs, prompt)
    r.raise_for_status()
    job = r.json()
    while job["status"] in ("queued", "running"):
        time.sleep(float(r.headers.get("Retry-After", 1.5)))
        r = client.get(job["urls"]["self"])
        job = r.json()
    if job["status"] not in ("succeeded", "partially_succeeded"):
        raise RuntimeError(f"{job['status']}: {job.get('errors')}")
    v = next(v for v in job["result"]["output"]["variants"] if v.get("status", "succeeded") == "succeeded")
    audio = client.get(v["files"]["audio"]["url"])
    audio.raise_for_status()
    return audio.content


def main(force=False):
    key = os.environ.get("MIRELO_API_KEY")
    if not key:
        print("MIRELO_API_KEY not set: nothing generated. The app falls back to synth beeps.")
        return 0
    os.makedirs(OUT, exist_ok=True)
    with httpx.Client(timeout=60, headers={"Authorization": f"Bearer {key}"}) as c:
        for name, (secs, prompt) in CLIPS.items():
            path = os.path.join(OUT, name + ".mp3")
            if os.path.exists(path) and not force:
                print(f"skip  {name}")
                continue
            try:
                data = generate(c, name, secs, prompt)
                with open(path, "wb") as f:
                    f.write(data)
                print(f"ok    {name} ({len(data) // 1024} KB)")
            except Exception as e:
                print(f"FAIL  {name}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main("--force" in sys.argv))
