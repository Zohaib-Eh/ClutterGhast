# Original brief (as given)

Desktop side of "Clutterghast", one product for a hackathon demo today (judging ~17:00 GMT, demo on Windows). Clutterghast should feel like one closely knit program, not separate apps.
- Desk watcher: FastAPI + OpenCV + YOLOv8n. Scores desk mess 0–100, maps to haunt level 0–5, pushes over WebSocket at /ws, single HTML frontend (haunting overlay + WebAudio). `--mock` or `--camera <DroidCam URL>`.
- Desktop ghost: PyQt6 transparent click-through overlay that follows the cursor, pyautogui actions only after confirmation. Hotkeys Ctrl+Alt+Space/D/V/M/T/Q.
- Web side "Ghost Duel" (Manus): players collect ghosts, bond one to their desk, battle friends. The bonded ghost is the same ghost that lives on the player's desktop, and only it grows from desk habits.

`--mock` must keep working throughout (demo fallback). Commit after each step.

1. ONE PROGRAM
   - `python clutterghast.py` (and `clutterghast.bat`) starts desk watcher + desktop ghost together, one config, clean shutdown on Ctrl+Alt+Q. `--mock` and `--camera <url>` flags.
   - User-facing text: no "Haunted Desk", no "Ghost Buddy", no "the game app". Product "Clutterghast"; ghost is "your ghost", shown by its own name once linked. Palette: dark purple/deep navy, teal and soft green glows, pale ghost whites.
   - Local API on http://localhost:8765 exposed by the ghost: POST /haunt {"level": 0-5}, POST /tidy (tidy flow, behind preview token and confirmation), POST /event {"type": "cleansed" | "unlocked" | "points" | "bond_changed", "text": "..."}. Fail silently if a component isn't up.

2. POINTS ENGINE (each tagged with kind)
   - clean_minutes: 1 pt per full minute at haunt level 0–1.
   - cleanse: 50 pts when mess score drops 30+ within 60 s. Save before/after JPEG snapshots, push "cleansed" event over /ws so frontend shows them. 5 min cooldown.
   - streak: 25 pts × streak day (max 5) for the first clean minute of each day.
   - focus: 1 pt per minute in a started focus session (start/stop button in UI).
   SQLite ledger: event_id (uuid4), timestamp, points, reason, kind, synced flag. Show running total and recent events in UI.

3. ANTI-CHEAT for frames
   Invalid if too dark (mean brightness < threshold), too uniform (low variance), or not resembling the desk (low ORB/histogram similarity to a reference frame captured at calibration). Invalid frames don't change score or earn points; UI shows "camera blocked", ghost looks suspicious. "Calibrate" button captures the reference frame.

4. LINKING AND SYNC
   Config (gitignored): GAME_URL, HD_SECRET, plus player_id and login_token filled by linking.
   "Link your desk" button asks for 6-digit code. POST {GAME_URL}/api/link header x-hd-secret body {"code": "482913"} → {"player_id", "name", "login_token"}; 404 invalid/expired. On success show "Linked as <name>" and load bonded ghost.
   POST {GAME_URL}/api/points header x-hd-secret, body {"player_id", "points", "reason", "source": "clutterghast", "event_id", "kind"} → 200 {"ok": true, "points", "bonded_ghost": GHOST, "unlocked": [{"species","name","type","sprite_url","cry_url"}]} or {"ok": true, "duplicate": true}; 400 bad body; 401 bad secret; 404 unknown player; 429 daily cap.
   GET {GAME_URL}/api/player/{player_id} → {"player_id","name","points","bonded_ghost": GHOST,"roster":[GHOST...]}
   GHOST = {"id","name","species","type","stage","level","xp","stat_bonuses","sprite_url","cry_url"}
   Background worker POSTs unsynced events. Merge clean_minutes into one event every 5 min, focus separately (same kind only); cleanse and streak immediately. Retry with backoff offline. Mark synced on 200 incl. duplicates. 429: stop syncing for the day. 401/404: show error in UI. Reasons in second person.
   "unlocked" in response → "Lost Soul found!" in UI and "unlocked" event to the ghost.
   "Open Ghost Duel" button opens GAME_URL/?player=<player_id>&t=<login_token>.

5. YOUR GHOST ON THE DESKTOP
   - After linking and every 30 s, GET player, check bonded_ghost. Cache sprite_url and cry_url locally (key species+stage); use instead of placeholder. Sprite sheet: single row, order idle, attack, hit, faint; frame size configurable.
   - If bonded ghost id, species or stage changes: swap/evolve animation, play new cry, introduces itself by name. Key demo moment.
   - Name, level and XP bar in a hover tooltip and in the desk watcher UI.
   - Mood follows haunt level. Helper features only at 0–2; above: "Clean your desk first."
   - "points" → "+50 XP" pop. "cleansed" → cheers. "unlocked" → celebrates, announces new Lost Soul.
   - Not linked or web unreachable → placeholder ghost, everything else works.
   - Tidy safety: demo folder with marker file only, preview token, never delete, undo.

6. MOCK WEB SIDE: `mock_game_server.py` (FastAPI, port 8090): /api/link, /api/points, /api/player exactly as above, in-memory. DEMO01 player, link code "000000", 3 ghosts one bonded, placeholder sprite sheets and cries as static files, kind validation, idempotency on event_id, 1,000/day cap (429), XP to bonded ghost, fake unlock on first cleanse, POST /debug/bond {"ghost_id"}. Pytest tests for points engine, anti-cheat, linking, sync against the mock.

7. SOUND: `scripts/gen_sfx.py` using Mirelo (https://api.mirelo.ai, POST /v3/text-to-sfx/generations, model "sfx-2.0", header "Authorization: Bearer $MIRELO_API_KEY"; check docs for fields) → ~12 clips of 1–3 s: ambient haunt loop per level band, flicker, whisper, scary sting, ghost grumble, calm chime, cleanse fanfare, points chime, Lost Soul found. Cache in static/sfx/, skip existing, commit them. Never call Mirelo at runtime, never commit the key.

8. WINDOWS DEMO READINESS: Windows paths, PyQt6 transparency/click-through, hotkeys without admin, OpenCV opening DroidCam HTTP URL. Hotkey to toggle camera/mock mid-demo; hidden "demo boost" key forcing a cleanse event. README with exact run steps.
