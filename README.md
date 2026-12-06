# Clutterghast (desktop)

Your desk makes your ghost. A camera scores how messy your real desk is. Your ghost is about the size of
your cursor and lives in a home spot at the bottom right of your screen. It only comes out with a reason:

| Desk | You | Your ghost |
|---|---|---|
| Tidy | Working | Stays home |
| Tidy | Away (no input for 60 s, or 10 s with `--demo`) | Takes your cursor, traces a heart, tells you what you earned, tidies `~/ClutterghastDemo` (undo with Ctrl+Alt+U) |
| Messy (level 4–5) | Working | Comes to your cursor, tugs it (4) or grabs and drags it (5), then flies home |
| Messy | Away | Sulks at home and leaves your cursor alone |

Touching the mouse or keyboard during a visit sends it home. Cleaning up earns points that sync to
Ghost Duel, where the same ghost grows.

## Install (Windows, Python 3.11+)

```bat
cd ClutterGhast
python -m pip install -r requirements.txt
copy config.example.json config.json
```

**One launch runs everything.** If `web-app/clutterghast-web` is present (run `npm install --omit=dev` there
once), `clutterghast.bat` starts the real Ghost Duel on `http://127.0.0.1:8787`, reads its desk secret from
`web-app/clutterghast-web/.env`, links your desk to the demo player the first time, and opens Ghost Duel and
the desk page as app windows (Edge/Chrome `--app`). Quitting Clutterghast stops the game server.
Game log: `data/ghost-duel.log`. Use `--mock-game` for the Python mock instead.

To use a Ghost Duel somewhere else, set `GAME_URL` and `HD_SECRET` in `config.json`. The file is gitignored.
For the real Ghost Duel use its public URL, or `http://127.0.0.1:8799` when its desktop build runs on
the same PC. Link with the 6-digit code the game shows (`000000` for the demo player).
`player_id` and `login_token` are filled in when you link your desk.

## Run

| What | Command |
|---|---|
| Demo fallback, fully offline (fake mess, mock Ghost Duel) | `clutterghast.bat --mock --mock-game --demo` |
| Fake mess, real Ghost Duel at `GAME_URL` | `clutterghast.bat --mock` |
| DroidCam phone camera | `clutterghast.bat --camera http://PHONE_IP:4747/video` |
| Webcam | `clutterghast.bat --camera 0` |
| Mock Ghost Duel alone (port 8090) | `python mock_game_server.py` |

This one process runs three things:

- the desk UI at http://127.0.0.1:8000, which opens automatically;
- your ghost overlay;
- your ghost's local API on :8765.

Quit with **Ctrl+Alt+Q**.

### Stage run-through (mock)

1. Start `clutterghast.bat --mock --mock-game --demo`.
2. In the desk UI, click **Link your desk** and enter `000000`. Your ghost swaps to Wispy, cries and introduces itself.
3. Drag the mess slider up, or press Ctrl+Alt+3, 4 or 5:
   - level 3: your ghost refuses to help;
   - level 4: it glitches and tugs your cursor;
   - level 5: it grabs your cursor and drags it.
   Move the mouse hard to fight it off.
   Your ghost only attacks while you're using the mouse or keyboard.
4. Drop the slider to 0, or press **Ctrl+Alt+Shift+B** (demo boost). You get the cleanse fanfare, +50, then **Lost Soul found!**
5. Let go of the mouse for 10 s. Your ghost grabs the cursor, flies to the Desktop, double-clicks the
   `ClutterghastDemo` shortcut and drags every loose file into its folder in the real Explorer window.
   It only ever touches `~/ClutterghastDemo` (the folder with the `.clutterghast-demo` marker).
   Ctrl+Alt+U undoes it. Or press Ctrl+Alt+T (opens the folder), then Ctrl+Alt+T again (tidies it).
   Press Esc (or Ctrl+Alt+C, or pull the mouse away) to stop it.
6. To simulate a re-bond in Ghost Duel, run the command below. Your ghost swaps within 30 s.
   `curl -X POST localhost:8090/debug/bond -H "content-type: application/json" -d "{\"ghost_id\":\"g2\"}"`

### Camera mode

1. Point the camera at your desk and click **Calibrate camera**. This saves the reference frame.
2. Frames don't count while the camera is covered, pointed at a blank wall, or turned away from your desk.
   - The UI shows "Camera blocked", and your ghost squints at you.
   - The thresholds are `dark_thresh`, `var_thresh` and `sim_thresh` in config.
3. The first camera start loads YOLOv8n, which takes about 30 s ("warming up").
4. Ctrl+Alt+M switches between camera and mock mid-demo.

## Hotkeys

| Keys | Does |
|---|---|
| Ctrl+Alt+Q | Quit everything |
| Ctrl+Alt+T | Tidy: preview, then press again to confirm (only at haunt level 0–2) |
| Ctrl+Alt+U | Undo the last tidy |
| Ctrl+Alt+M | Camera / mock mode |
| Ctrl+Alt+C | Calm mode (no haunting) |
| Ctrl+Alt+D | Hide / show your ghost |
| Ctrl+Alt+Space | Your ghost reads out your status |
| Ctrl+Alt+0…5 | Mock mode: jump to that haunt level |
| Ctrl+Alt+Shift+B | Demo boost: force a cleanse (hidden) |

You can also escape a cursor grab by:

- moving the mouse against it;
- Ctrl+Alt+C;
- Ctrl+Alt+Q.

Your ghost only ever moves the cursor. It never clicks or types.

## Points

| Kind | Rule |
|---|---|
| clean_minutes | 1 per full minute at haunt level 0–1 |
| cleanse | 50 when the mess drops 30+ within 60 s (5 min cooldown); saves before/after photos |
| streak | 25 × streak day (max 5), on the first clean minute of each day |
| focus | 1 per minute of a focus session (Start focus in the UI) |

- **Ledger:** `data/ledger.db` (SQLite).
- **Syncing:** cleanses and streaks sync straight away. Clean minutes and focus minutes are batched every 5 min.
- **Errors:** offline retries back off, and a 429 pauses syncing until midnight.

## Local API (your ghost, :8765)

- `POST /haunt {"level": 0-5}`
- `POST /event {"type": "cleansed"|"unlocked"|"points"|"bond_changed", "text": "..."}`
- `POST /ghost {GHOST}`
- `POST /tidy {}` returns a preview and a token. `{"token": ...}` applies it. `{"undo": true}` undoes it.

The Ghost Duel desktop app can call these directly.

## Tests

```bat
python -m pytest -q
```

## Sound

Generate the sound effects once with Mirelo. The clips land in `static/sfx/`; commit them.
Without them, the desk UI uses synth beeps.

```bat
set MIRELO_API_KEY=...
python scripts\gen_sfx.py
```

The key is only read from the environment. Clutterghast never calls Mirelo at runtime.

## Troubleshooting

| Problem | Fix |
|---|---|
| Port 8000, 8765 or 8090 is busy | Close the old run with Ctrl+Alt+Q or Task Manager, or change `watcher_port` / `ghost_port` in config |
| DroidCam won't open | The phone and PC must be on the same Wi-Fi. Open the URL in a browser first. Try `/mjpegfeed` instead of `/video` |
| No voice | edge-tts needs internet. The speech bubbles still work |
| Your ghost isn't visible | Press Ctrl+Alt+D. On a second screen, it follows the cursor there |
