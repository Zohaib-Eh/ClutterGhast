# Your ghost: home spot, away visits, cursor-sized (short design)

Approved by the user on 2026-12-06.

## Intent
The ghost shouldn't follow you all the time. It lives in a home spot and comes to your cursor only when it has a
reason. When your desk is tidy and you're away, it does good things. When your desk is messy and you're working,
it annoys you into tidying. It is about cursor size, so it looks like it is cutely dragging the cursor.

## Approaches
- **Windows `GetLastInputInfo` via ctypes (picked).** It is system-wide, needs no admin rights, and is not
  reset by the ghost's own `SetCursorPos` (verified on this PC: idle 9.45 s became 9.59 s after the move).
- pynput mouse/keyboard listener. Rejected: it would count the ghost's own drags as user activity.

## Behaviour
- **Home:** the bottom-right of the primary screen's available area, floating.
- **Away:** idle >= `idle_s` (60 s; `--demo` sets 10 s). **Active:** idle < 5 s.

| Level | Active | Away |
|---|---|---|
| 0–2 | stays home (2 grumbles) | once per away stretch: fly to cursor, trace a heart, gift note with points earned while away; if the demo folder has loose files, open it in Explorer, sort them, announce with undo hint; fly home |
| 3 | nags from home | sulks at home |
| 4–5 | visits the cursor to tug (4) or grab and drag (5), then home | sulks and glitches at home, cursor untouched |

- Any user input during a visit aborts it and the ghost flies home.
- Away tidy runs without a confirm step (user decision, option C). It still needs the marker file, never deletes,
  and keeps undo (Ctrl+Alt+U).
- Size: `ghost_size` (default 36 px). While dragging, the ghost holds the cursor tip.
- Assets: Manus sheets drop in through config, with no code change.
