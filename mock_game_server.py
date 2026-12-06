"""Mock Ghost Duel (port 8090): /api/link, /api/points, /api/player, in memory.

    python mock_game_server.py          # player DEMO01, link code 000000
    POST /debug/bond {"ghost_id": "g2"} # simulate re-bonding in Ghost Duel
"""
import copy
import datetime as dt
import json
import os

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.staticfiles import StaticFiles

SECRET = os.environ.get("HD_SECRET", "dev-secret")
CAP = 1000
KINDS = {"clean_minutes", "cleanse", "streak", "focus"}

BUNDLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "ghosts")
with open(os.path.join(BUNDLE, "sprites", "meta.json"), encoding="utf-8") as f:
    META = json.load(f)
LINES = {}                                   # line -> [stage1, stage2, stage3 species]
for _sp, _m in sorted(META.items(), key=lambda kv: kv[1]["stage"]):
    LINES.setdefault(_m["line"], []).append(_sp)
TYPES = {"shade": "shadow", "banshee": "sound", "wisp": "light", "polter": "poltergeist"}


def _ghost(gid, sp):
    line = META[sp]["line"]
    return {"id": gid, "name": sp.title(), "species": sp, "line": line, "type": TYPES[line.split("_")[0]],
            "stage": META[sp]["stage"], "level": 1, "xp": 0, "stat_bonuses": {"hp": 0, "atk": 0, "def": 0}}


def reset():
    STATE.clear()
    STATE.update({
        "players": {"DEMO01": {"name": "Demo Player", "points": 0, "bonded": "g1", "roster": ["g1", "g2", "g3"]}},
        "ghosts": {"g1": _ghost("g1", "nib"), "g2": _ghost("g2", "glim"), "g3": _ghost("g3", "kettle")},
        "codes": {"000000": "DEMO01"},
        "seen": set(), "today": {}, "day": dt.date.today(), "unlocked": set(), "log": [],
    })


STATE = {}
reset()
app = FastAPI(title="Mock Ghost Duel")
app.mount("/ghosts", StaticFiles(directory=BUNDLE), name="ghosts")


def _auth(secret):
    if secret != SECRET:
        raise HTTPException(401, "bad secret")


def _public(g, req):
    base = str(req.base_url).rstrip("/")
    out = {k: v for k, v in copy.deepcopy(g).items() if k != "line"}
    return {**out, "sprite_url": f"{base}/ghosts/sprites/{g['species']}.png",
            "cry_url": f"{base}/ghosts/cries/{g['species']}.mp3"}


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
    stage = 3 if g["level"] >= 6 else 2 if g["level"] >= 3 else 1   # evolve along the line
    if stage > g["stage"]:
        g["stage"], g["species"] = stage, LINES[g["line"]][stage - 1]
        g["name"] = g["species"].title()
    unlocked = []
    if body["kind"] == "cleanse" and pid not in STATE["unlocked"]:
        STATE["unlocked"].add(pid)
        STATE["ghosts"]["g4"] = _ghost("g4", "fluff")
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
