# Clutterghast desktop side: design

Date: 2026-12-06. Hackathon demo today, judging ~17:00 GMT, on Windows.

## Intent

Clutterghast is one Windows program: a camera watches your real desk, scores the mess and drives a ghost
that lives on your PC desktop. A tidy desk makes the ghost a helper (it tidies your PC files, cheers your
progress). A messy desk makes it haunt you, up to grabbing and dragging your cursor. Keeping your desk clean
earns points that sync to the web game "Ghost Duel" (built separately in Manus), where the same bonded ghost
grows. Inspiration: HeyClicky (an AI buddy next to the cursor), with a mood driven by your physical desk.

Success: a reliable on-stage demo. Messy desk, ghost drags your cursor. Clean desk, cleanse fanfare, points,
"Lost Soul found!", the ghost evolves or swaps on the desktop. It must work offline with `--mock`.

## Goals

The brief's steps 1 to 8 (the pasted brief is the source of truth for API shapes, point rules and sync rules),
adapted because **no code exists yet**: both components are built from scratch in this repo.

## Non-goals (for today)

- "Ask": the vision-LLM Q&A, screen reading and pointing at UI. Left for later; no LLM dependency.
- Voice input.
- Window management or any clicking or typing on the user's behalf.

## Anti-goals

- A haunt that can trap the presenter: the cursor drag must always be escapable.
- Any file deletion, or touching files outside the marked demo folder.
- A demo that breaks when Wi-Fi, the camera or the web side is down.

## Approaches

- **A. One process, threads (picked).** The Qt ghost runs on the main thread. The desk-watcher FastAPI (:8000,
  UI + /ws) and the ghost local API (:8765) run on uvicorn threads. The camera loop runs on its own thread.
  There is one shared config object. Ctrl+Alt+Q quits everything. Fastest to build, no stray processes on stage.
  Risk: a hard camera crash kills the ghost, mitigated by try/except in the loop.
- **B. Launcher plus two child processes.** Matches "process tree" literally and isolates crashes, but needs config
  via file and Windows child-kill glue. Rejected as slower with no demo gain.

The components still talk over HTTP on :8765, as the brief requires, so they can be split later.

## Decided

- Entry point `clutterghast.py` and `clutterghast.bat`, with flags `--mock` and `--camera <url>`.
  Per-component debug runners may exist.
- User-facing names: "Clutterghast", "your ghost", or the ghost's own name once linked. Palette: deep navy and
  dark purple background, teal and soft-green glows, pale ghost white.
- Mess score: YOLOv8n object count and clutter area, 0–100, mapped to haunt level 0–5. `--mock` replaces the
  camera with a synthetic score that the UI and hotkeys can drive.
- Ghost moods:
  - 0–1: helpful.
  - 2: grumbles but helps.
  - 3: refuses help ("Clean your desk first"), sulks.
  - 4: shakes, glitches, whispers; small cursor tug (about 80 px).
  - 5: poltergeist. LOCK ON (red eyes, flicker sfx), SWOOP to the cursor (about 0.4 s), GRAB (attack frame,
    grumble), DRAG the cursor along a curve (about 1 s, 300–600 px) with the cursor trailing the ghost's hand,
    DROP and cackle. Cooldown 10–20 s.
- Haunt safety: it moves the cursor only (never clicks or types). Bursts are at most about 1.5 s. A hard mouse
  move by the user breaks the grab (hit frame, "ow!"). Ctrl+Alt+Q quits. A calm-mode hotkey disables haunting.
  The pyautogui corner failsafe stays on.
- Helper ("tidy your PC"): file sorting only, inside a demo folder that contains a marker file. It shows a
  preview with a token, needs confirmation, never deletes, and has undo. Allowed only at levels 0–2.
- The points engine, anti-cheat, linking and sync, bonded ghost, mock web side, Mirelo SFX script and Windows
  readiness follow the brief exactly.

## Builder's calls (from the review; check these)

1. **Ownership:** the desk watcher owns the frames, the score, anti-cheat, the points engine, the SQLite ledger
   (a single lock around the connection), the sync worker, linking and the web UI. The ghost is a consumer: it
   gets /haunt and /event on :8765 and polls the player for its sprite.
2. **Assets:** sprite sheets are PNG with alpha, frames in one horizontal row (idle, attack, hit, faint), with the
   frame size in config. Cries are played with QMediaPlayer, so both mp3 and wav work.
3. **Web side:** GAME_URL comes from config, and the default is the mock at http://127.0.0.1:8090. The
   `--mock-game` flag starts `mock_game_server.py` in-process on a thread, so the demo works with no Manus.
   `--mock` stays camera-only.
4. **Levels:** the score is smoothed with a median of the last 5 valid scores. Bands are 0–15, 16–30, 31–45,
   46–60, 61–80 and 81–100. A new level is applied only after it holds for 2 s, which stops flicker on stage.
   The thresholds live in config.
5. **Cleanse and demo boost:** calibration should be done on the real desk, in any state (it checks only that
   the camera still sees the desk). The demo boost key writes a real cleanse to the ledger, through the normal
   cooldown bypass. It then syncs, so the real unlock flow fires.
6. **Tidy:** the folder is set in config, default `~/ClutterghastDemo`, and must contain `.clutterghast-demo`.
   Files are sorted by extension into Images, Docs, Archives, Code and Other. There is a single-level undo.
   `/tidy` takes {"confirm_token"?}: with no token it returns a preview plus a token, and with the token it
   applies the moves.

## Left to the builder

- Module layout. The exact mess formula. Anti-cheat thresholds, which must be tunable in config.
- Placeholder pixel ghost art and placeholder sprite sheets and cries in the mock.
- Hotkey library choice: it must work without admin rights on Windows (pynput is the likely choice).
- Sprite frame size: a config value, default 64x64, to be confirmed from Manus.
