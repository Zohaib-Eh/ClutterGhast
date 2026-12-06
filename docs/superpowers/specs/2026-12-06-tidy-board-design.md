# Tidy board: your ghost carries each file (short design)

Approved by the user on 2026-12-06 (option C).

## Approaches
- **A. Real drag-and-drop in Explorer.** Rejected: it needs real clicks, which breaks "never clicks", and is fragile.
- **B. Puppet the cursor over Explorer.** Rejected: icon positions are unreliable, Explorer refreshes in jumps,
  and the window can open behind others.
- **C. Clutterghast's own board (picked).** We control the layout, cursor path and timing, and every drop really
  moves the file on disk.

## Behaviour
- **Trigger 1:** the away visit (heart, then the board if there are loose files).
- **Trigger 2:** Ctrl+Alt+T. The first press shows the board as a preview; the second press runs it, so
  confirm-first is kept. It is refused at level 3 and above.
- **The board:** about 900x560, centred, on top, click-through. Loose files are scattered as thumbnails or file
  icons. Five folders (Images, Docs, Archives, Code, Other) have counters. The title shows "N left".
- **Per file (~0.45 s):** the cursor goes to the file, picks it up, carries it on an arc and drops it in its
  folder. The real move happens at the drop.
- **The end:** "All tidy", the ghost cheers, the board fades after 2 s, and the undo hint appears.
- **Interruptions:** any real input stops the run. Sorted files stay sorted, and undo restores everything
  moved so far.
- **Kept rules:** no clicks, no deletes, marker file required.
