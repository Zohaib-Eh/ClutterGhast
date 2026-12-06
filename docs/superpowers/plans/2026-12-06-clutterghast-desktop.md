# Clutterghast Desktop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One Windows program, `clutterghast.py`. It runs a desk watcher (camera → mess score → haunt level →
points → Ghost Duel sync) and a desktop ghost overlay that helps when the desk is clean and grabs your cursor
when it is messy.

**Architecture:** A single process. The Qt ghost runs on the main thread. Two uvicorn threads run the watcher
(:8000, UI + /ws) and the ghost API (:8765). A camera/mock loop thread feeds the score, and a sync worker thread
talks to GAME_URL. The watcher calls the ghost only over HTTP on :8765 and fails silently.

**Tech Stack:** Python 3.13, FastAPI/uvicorn, httpx, OpenCV, ultralytics YOLOv8n (camera mode only), PyQt6
(+QtMultimedia), pynput, edge-tts (optional), sqlite3, pytest.

**Spec:** `docs/superpowers/specs/2026-12-06-clutterghast-desktop-design.md` + `docs/brief.md` (API shapes, point rules).

## Global Constraints

- `--mock` works after every task (no camera, no YOLO import, no network required).
- User-facing text never says "Haunted Desk", "Ghost Buddy" or "the game app". Use "Clutterghast", "your ghost",
  or the ghost's name.
- Palette: bg `#0d0b1f` / `#1a1033`, teal `#2de2c5`, soft green `#7dffb0`, ghost white `#eef1ff`.
- Point reasons are in second person ("you cleaned your desk").
- The ghost moves the cursor only (never clicks or types). Bursts are ≤1.5 s. User movement breaks the grab.
  Ctrl+Alt+Q quits.
- Tidy never deletes and only acts in a folder containing `.clutterghast-demo`.
- `config.json`, `data/`, `.env` are gitignored. The Mirelo key is never committed and never used at runtime.
- Ports: watcher 8000, ghost 8765, mock game 8090.

## Review Focus

1. Camera URL unreachable or drops mid-demo: the loop keeps running, the UI shows "camera offline", and the
   level holds. Test: `test_camera_loop_survives_read_failure` (Task 3).
2. GAME_URL down during sync: events stay unsynced and retry with backoff; nothing crashes. Test:
   `test_sync_offline_keeps_unsynced` (Task 5).
3. Port 8765 not up when the watcher posts /haunt: no exception escapes. Test: `test_notify_ghost_silent_when_down`
   (Task 2).
4. Sprite download fails or returns a non-image: the placeholder ghost stays. Test: `test_bad_sprite_falls_back`
   (Task 6).
5. Tidy target missing the marker or containing nested folders: it refuses, and no files move. Test:
   `test_tidy_refuses_without_marker` (Task 7).

---

### Task 1: Skeleton, config, mock score, one entry point

**Files:** Create `clutterghast.py`, `clutterghast.bat`, `cg/__init__.py`, `cg/config.py`, `cg/levels.py`,
`requirements.txt`, `.gitignore`, `tests/test_levels.py`

**Interfaces:**
- `cg.config.Config` (dataclass): game_url="http://127.0.0.1:8090", hd_secret="dev-secret", player_id="",
  login_token="", frame_w=64, frame_h=64, demo_dir="~/ClutterghastDemo", level_bands=[15,30,45,60,80],
  dark_thresh=35, var_thresh=150, sim_thresh=0.35. `load(path="config.json") -> Config` and `save()`.
- `cg.levels.score_to_level(score: float, bands) -> int` (0–5).
- `cg.levels.LevelTracker(bands, dwell=2.0)`: `.update(score, now) -> int` (median of last 5, new level only after
  being held ≥dwell).

- [ ] Test: `score_to_level(0)==0`, `(15)==0`, `(16)==1`, `(81)==5`. LevelTracker: a single 90 spike after five
  10s stays 0; sustained 90 for 2.1 s gives 5.
- [ ] Implement. `clutterghast.py` argparse: `--mock`, `--camera URL`, `--mock-game`, `--no-ghost`. Start threads
  (stubs for now) and exit on Ctrl+C. The `.bat` runs `python clutterghast.py %*`.
- [ ] `pytest -q`, then git init and commit "feat: skeleton, config, level mapping".

### Task 2: Watcher server, UI, /ws, mock loop, ghost notify

**Files:** Create `cg/watcher.py`, `cg/notify.py`, `static/index.html`, `tests/test_watcher.py`

**Interfaces:**
- `cg.notify.post_ghost(path: str, body: dict) -> None`: httpx POST to `http://127.0.0.1:8765{path}`, timeout
  0.5 s, swallows all errors.
- `cg.watcher.State`: score, level, valid, reason, mode ("mock"/"camera"), total, recent, ghost (dict|None),
  linked_name, error, focus_on.
- `cg.watcher.make_app(state, engine, sync) -> FastAPI`. Routes:
  - `GET /` (the UI), `/ws` (pushes the state JSON every 0.5 s plus one-off events `{"event": ...}`).
  - `POST /api/mock_score {"score"}`, `/api/calibrate`, `/api/focus {"on"}`, `/api/link {"code"}`,
    `/api/open_duel`, `/api/toggle_mode`, `/api/boost`.
  - `GET /snapshots/{name}`.
- `cg.watcher.broadcast(event: dict)`: thread-safe, via `asyncio.run_coroutine_threadsafe` onto the server loop.
- On a level change: `post_ghost("/haunt", {"level": n})`.

- [ ] Tests: `test_notify_ghost_silent_when_down` (nothing on 8765, no raise, <1 s).
  `test_mock_score_sets_level` (TestClient POST mock_score 90 → state.score 90).
- [ ] UI (single HTML file): palette; big haunt-level orb with a flicker overlay whose intensity scales with level;
  mock score slider; buttons Calibrate / Focus start-stop / Link your desk / Open Ghost Duel; points total and the
  last 10 events; ghost card (name, Lv, XP bar); "camera blocked" banner; cleanse before/after modal;
  "Lost Soul found!" modal. WebAudio plays `static/sfx/*.mp3` if present, else oscillator beeps.
- [ ] Commit "feat: watcher server, UI, mock loop".

### Task 3: Camera scoring + anti-cheat

**Files:** Create `cg/vision.py`, `cg/anticheat.py`, `tests/test_anticheat.py`

**Interfaces:**
- `cg.anticheat.check_frame(frame_bgr, ref_bgr|None, cfg) -> tuple[bool, str]`. Reasons are "ok", "too dark",
  "too uniform", "not your desk". The similarity is `0.5*hist_corr + 0.5*min(1, orb_good_matches/60)`.
- `cg.vision.Camera(url)`: `.read() -> frame|None`. It reconnects on failure, uses `cv2.CAP_FFMPEG` for http URLs,
  and accepts int index strings.
- `cg.vision.mess_score(frame) -> float`: YOLOv8n is lazy-imported. The score is
  `min(100, 8*count_non_person + 120*bbox_area_fraction)`.
- The camera loop: invalid frame → state.valid=False, reason set, score unchanged, ghost
  `post_ghost("/event", {"type":"suspicious"})`. A read failure → "camera offline" and the loop continues.

- [ ] Tests: black frame → (False, "too dark"); flat gray 128 → (False, "too uniform"); random-noise desk vs
  itself → True; vs a different noise pattern + gradient → (False, "not your desk"). Also
  `test_camera_loop_survives_read_failure` (a fake camera returns None 3 times, then a frame).
- [ ] Commit "feat: camera scoring and anti-cheat".

### Task 4: Points engine + ledger

**Files:** Create `cg/points.py`, `tests/test_points.py`

**Interfaces:**
- `Ledger(path)`: `add(points, reason, kind) -> dict`, `unsynced(kind=None) -> list[dict]`,
  `mark_synced(ids)`, `total() -> int`, `recent(n=10)`, `meta_get/meta_set(key, val)` (streak state). Columns:
  event_id TEXT PK, ts REAL, points INT, reason TEXT, kind TEXT, synced INT. One `threading.Lock`,
  `check_same_thread=False`.
- `PointsEngine(ledger, on_event)`: `tick(now: float, score: float, level: int, valid: bool, frame=None)`,
  `set_focus(on, now)`, `force_cleanse(now, frame=None)`. `on_event(dict)` receives
  `{"event":"points"|"cleansed", ...}`.
- Rules (exact):
  - clean minute = 60 consecutive valid seconds at level ≤1 → +1 "you kept your desk clean for a minute".
  - streak: the first clean minute of a local date → 25×min(day,5). Day is +1 if the last streak date was
    yesterday, else 1. Reason "you're on a {n}-day clean streak".
  - cleanse: max(score over the last 60 s) − current ≥ 30, and ≥300 s since the last cleanse → +50 "you cleansed
    your desk". Save `data/snapshots/{id}_before.jpg` / `_after.jpg` when frames exist.
  - focus: +1 per full minute while on, "you stayed focused for a minute".
  - invalid frames: no accrual, and the clean-minute timer resets.

- [ ] Tests: clean minutes (61 s at level 0 → 1 clean + 1 streak event); cleanse fires on 80→45 in 30 s; no second
  cleanse within 300 s; streak day 2 with a seeded yesterday → 50; focus 125 s → 2; invalid frames → 0 points.
- [ ] Wire the engine into the watcher loop. Commit "feat: points engine and ledger".

### Task 5: Game client, linking, sync worker + mock game server

**Files:** Create `cg/game.py`, `mock_game_server.py`, `mock_assets/` (generated at import), `tests/test_sync.py`

**Interfaces:**
- `GameClient(cfg)`: `link(code) -> dict` (raises `GameError(status)`), `post_points(ev: dict) -> (status, json)`,
  `get_player() -> dict|None`.
- `SyncWorker(ledger, client, state, on_unlock)`: `.run_once(now) -> None` (testable), `.start()` (a thread loop
  every 2 s).
  - Batching: unsynced clean_minutes (and focus, separately) are merged into one POST once the oldest is ≥300 s
    old. cleanse and streak go immediately. The merged event_id is uuid5 of the joined ids, so retries are
    idempotent.
  - Status handling: 200 → mark synced. 429 → pause until local midnight. 401/404 → state.error text.
    Network error → backoff 2,4,8…60 s.
  - A response with "unlocked" calls `on_unlock(list)`. A response with "bonded_ghost" updates state.ghost.
- `mock_game_server.app` (port 8090):
  - Player DEMO01 "Demo Player", code "000000", secret from env `HD_SECRET` default "dev-secret".
  - Ghosts g1 Wispy (bonded), g2 Grumbleshade and g3 Mosslantern, with sprite `/static/{species}_{stage}.png`
    (a 4×64px frame PNG drawn with numpy+cv2) and cry `/static/{species}.wav` (a generated tone).
  - Validation: kind ∈ 4 kinds, points int>0 → else 400. Idempotency set. A cap of 1000/day → 429.
    xp += points to the bonded ghost; level = 1 + xp//100; stage 2 once level ≥3.
  - The first cleanse unlocks "Lost Soul" Hollowmoth. `POST /debug/bond {"ghost_id"}`.
- `--mock-game` runs this app on a uvicorn thread.

- [ ] Tests (TestClient-backed transport via `httpx.MockTransport` → mock app):
  - link 000000 ok, 123456 → 404, bad secret → 401;
  - points sync marks synced; duplicate event_id → duplicate true, marked synced;
  - clean_minutes merging (3 events → 1 POST with points 3);
  - first cleanse → unlocked;
  - cap → 429 pauses;
  - `test_sync_offline_keeps_unsynced`.
- [ ] Commit "feat: linking, sync worker, mock Ghost Duel".

### Task 6: Desktop ghost overlay + local API

**Files:** Create `cg/ghost/overlay.py`, `cg/ghost/api.py`, `cg/ghost/sprites.py`, `cg/ghost/haunt.py`,
`tests/test_ghost_logic.py`

**Interfaces:**
- `ghost.api.make_app(bridge) -> FastAPI`: `POST /haunt`, `/event`, `/tidy`, `/ghost` (the bonded ghost dict).
  The bridge is a QObject with pyqtSignals `haunt(int)`, `event(dict)`, `ghost(dict)`, invoked cross-thread.
- `sprites.load_sheet(path, fw, fh) -> list[QPixmap]|None` (None on bad image). `sprites.cache_assets(ghost, cfg)
  -> (png_path|None, cry_path|None)` stores into `data/cache/{species}_{stage}.*`. `sprites.placeholder_frames()`
  draws the pixel ghost.
- `haunt.DragPlan(start, ghost_pos, now)`: phases lock(0.3 s), swoop(0.4 s), grab(0.15 s), drag(1.0 s,
  quadratic-bezier 300–600 px), drop. `.cursor_target(now) -> (x,y)|None`. `user_broke(expected, actual) -> bool`
  (deviation >60 px).
- The overlay: a frameless, always-on-top, translucent `Qt.Tool` with `WindowTransparentForInput`, 30 fps timer.
  It follows the cursor with lag. Mood comes from the level (0–1 helpful bob, 2 grumble, 3 sulk + "Clean your desk
  first.", 4 shake + glitch + 80 px tug every 15–25 s, 5 DragPlan every 10–20 s).
  - The cursor is moved via `QCursor.setPos`, which needs no pyautogui or admin rights.
  - Hover tooltip (cursor within the ghost rect): name, Lv, XP bar.
  - Events: points → "+N XP" pop; cleansed → cheer bounce; unlocked → celebrate + speech "A Lost Soul joined you:
    {name}!"; suspicious → squint eyes "...I see you."
  - A ghost change (id/species/stage) → spin+flash 1.2 s, play the cry (QMediaPlayer), speech "I'm {name}!
    Your ghost now."
  - Speech is a bubble plus edge-tts if installed (async, ignored on failure).
- The ghost polls `GET {game_url}/api/player/{id}` every 30 s when linked.

- [ ] Tests (no QApplication needed for the pure parts): DragPlan phases and that the target ends ≥300 px from
  start; `user_broke` thresholds; `test_bad_sprite_falls_back` (garbage bytes → load returns None).
- [ ] Commit "feat: desktop ghost overlay, local API, cursor grab haunt".

### Task 7: Tidy + hotkeys

**Files:** Create `cg/tidy.py`, `cg/hotkeys.py`, `tests/test_tidy.py`

**Interfaces:**
- `tidy.preview(dir) -> {"token", "moves":[[src,dst],...]}`, `tidy.apply(dir, token) -> {"moved": n}`,
  `tidy.undo(dir) -> {"restored": n}`.
  - It refuses (`TidyError`) without `.clutterghast-demo`, at level >2 (checked in the API), or with a stale token.
  - Top-level files only. It never overwrites (appends " (1)"). The undo log is `.clutterghast-undo.json`.
- `hotkeys.start(handlers: dict[str, callable])` with pynput GlobalHotKeys:
  - `<ctrl>+<alt>+q` quit, `+t` tidy preview/confirm, `+u` undo, `+m` toggle mock/camera, `+c` calm mode;
  - `<ctrl>+<alt>+<shift>+b` demo boost (hidden);
  - `+space` speak status, `+d` show/hide ghost.
- Handlers are marshalled to Qt via the bridge signal.

- [ ] Tests: preview/apply/undo round trip; `test_tidy_refuses_without_marker`; a bad token raises; nothing is
  deleted (the file count is equal after undo).
- [ ] Commit "feat: tidy and hotkeys".

### Task 8: SFX script, Windows readiness, README

**Files:** Create `scripts/gen_sfx.py`, `README.md`, `static/sfx/*.mp3` (if a key is available)

- [ ] Check the Mirelo docs for the request/response fields. The script reads `MIRELO_API_KEY` from env, generates
  12 named clips, skips existing ones, and exits cleanly without a key.
- [ ] Smoke test on Windows: `python clutterghast.py --mock --mock-game` launches, the UI loads at :8000, the
  ghost is visible and click-through, the mock slider at 90 → a drag within 20 s, link 000000 → ghost swaps,
  Ctrl+Alt+Shift+B → cleanse → unlock modal + ghost celebrates, Ctrl+Alt+Q exits with no leftover python process.
- [ ] README: install, run (mock / DroidCam), hotkeys, linking, tests, troubleshooting.
- [ ] Commit "docs: README, sfx generator, Windows checks".
