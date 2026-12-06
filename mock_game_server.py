"""Mock Ghost Duel (port 8090): /api/link, /api/points, /api/player, in memory.

    python mock_game_server.py          # player DEMO01, link code 000000
    POST /debug/bond {"ghost_id": "g2"} # simulate re-bonding in Ghost Duel
"""
import copy
import datetime as dt
import math
import os
import struct
import wave

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.staticfiles import StaticFiles

from cg import art

SECRET = os.environ.get("HD_SECRET", "dev-secret")
CAP = 1000
KINDS = {"clean_minutes", "cleanse", "streak", "focus"}
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "mock_assets")

SPECIES = {  # species: (name, type, body colour per stage, glow, cry pitch)
    "wisp": ("Wispy", "spirit", {1: (238, 241, 255), 2: (200, 255, 236)}, (45, 226, 197), 660),
    "shade": ("Grumbleshade", "shadow", {1: (150, 130, 220), 2: (110, 80, 200)}, (180, 120, 255), 220),
    "lantern": ("Mosslantern", "nature", {1: (170, 255, 190), 2: (125, 255, 176)}, (125, 255, 176), 440),
    "moth": ("Hollowmoth", "lost soul", {1: (255, 236, 200), 2: (255, 210, 160)}, (255, 220, 120), 880),
}


def _make_assets():
    os.makedirs(ASSETS, exist_ok=True)
    for sp, (_, _, bodies, glow, pitch) in SPECIES.items():
        for stage, body in bodies.items():
            p = os.path.join(ASSETS, f"{sp}_{stage}.png")
            if not os.path.exists(p):
                art.save_png(p, art.sheet(body=body, glow=glow, size=64))
        p = os.path.join(ASSETS, f"{sp}.wav")
        if not os.path.exists(p):
            rate, n = 22050, int(22050 * 0.6)
            with wave.open(p, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
                w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * (pitch + 300 * i / n) * i / rate)
                                                               * (1 - i / n))) for i in range(n)))


def _ghost(gid, sp):
    name, typ = SPECIES[sp][:2]
    return {"id": gid, "name": name, "species": sp, "type": typ, "stage": 1, "level": 1, "xp": 0,
            "stat_bonuses": {"hp": 0, "atk": 0, "def": 0}}


def reset():
    STATE.clear()
    STATE.update({
        "players": {"DEMO01": {"name": "Demo Player", "points": 0, "bonded": "g1", "roster": ["g1", "g2", "g3"]}},
        "ghosts": {"g1": _ghost("g1", "wisp"), "g2": _ghost("g2", "shade"), "g3": _ghost("g3", "lantern")},
        "codes": {"000000": "DEMO01"},
        "seen": set(), "today": {}, "day": dt.date.today(), "unlocked": set(), "log": [],
    })


STATE = {}
reset()
_make_assets()
app = FastAPI(title="Mock Ghost Duel")
app.mount("/static", StaticFiles(directory=ASSETS), name="static")


def _auth(secret):
    if secret != SECRET:
        raise HTTPException(401, "bad secret")


def _public(g, req):
    base = str(req.base_url).rstrip("/")
    return {**copy.deepcopy(g), "sprite_url": f"{base}/static/{g['species']}_{g['stage']}.png",
            "cry_url": f"{base}/static/{g['species']}.wav"}


@app.post("/api/link")
def link(body: dict, req: Request, x_hd_secret: str = Header(None)):
    _auth(x_hd_secret)
    pid = STATE["codes"].get(str(body.get("code", "")))
    if not pid:
        raise HTTPException(404, "invalid or expired code")
    return {"player_id": pid, "name": STATE["players"][pid]["name"], "login_token": f"tok-{pid}"}


@app.post("/api/points")
def points(body: dict, req: Request, x_hd_secret: str = Header(None)):
    _auth(x_hd_secret)
    if (body.get("kind") not in KINDS or not isinstance(body.get("points"), int) or body["points"] <= 0
            or not body.get("event_id") or not body.get("player_id")):
        raise HTTPException(400, "bad body")
    p = STATE["players"].get(body["player_id"])
    if not p:
        raise HTTPException(404, "unknown player")
    if body["event_id"] in STATE["seen"]:
        return {"ok": True, "duplicate": True}
    if STATE["day"] != dt.date.today():
        STATE["day"], STATE["today"] = dt.date.today(), {}
    pid = body["player_id"]
    if STATE["today"].get(pid, 0) + body["points"] > CAP:
        raise HTTPException(429, "daily cap")
    STATE["seen"].add(body["event_id"])
    STATE["today"][pid] = STATE["today"].get(pid, 0) + body["points"]
    STATE["log"].append(body)
    p["points"] += body["points"]
    g = STATE["ghosts"][p["bonded"]]
    g["xp"] += body["points"]
    g["level"] = 1 + g["xp"] // 100
    g["stage"] = 2 if g["level"] >= 3 else 1
    unlocked = []
    if body["kind"] == "cleanse" and pid not in STATE["unlocked"]:
        STATE["unlocked"].add(pid)
        STATE["ghosts"]["g4"] = _ghost("g4", "moth")
        p["roster"].append("g4")
        u = _public(STATE["ghosts"]["g4"], req)
        unlocked.append({k: u[k] for k in ("species", "name", "type", "sprite_url", "cry_url")})
    return {"ok": True, "points": p["points"], "bonded_ghost": _public(g, req), "unlocked": unlocked}


@app.get("/api/player/{pid}")
def player(pid: str, req: Request):
    p = STATE["players"].get(pid)
    if not p:
        raise HTTPException(404, "unknown player")
    return {"player_id": pid, "name": p["name"], "points": p["points"],
            "bonded_ghost": _public(STATE["ghosts"][p["bonded"]], req),
            "roster": [_public(STATE["ghosts"][g], req) for g in p["roster"]]}


@app.post("/debug/bond")
def debug_bond(body: dict):
    gid = body.get("ghost_id")
    p = STATE["players"]["DEMO01"]
    if gid not in p["roster"]:
        raise HTTPException(404, "not in roster")
    p["bonded"] = gid
    return {"ok": True, "bonded": gid}


@app.get("/")
def home(player: str = "", t: str = ""):
    return {"mock": "Ghost Duel", "player": player, "hint": "the real Ghost Duel opens here"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8090)
