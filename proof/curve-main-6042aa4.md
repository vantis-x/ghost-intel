# The proof on main 6042aa4 (2026-12-13, before lanes 21a to 21d)

Made by `bash scripts/ghost-proof run`, three times on the same code (run 1 with the persistent cache and an empty-memory baseline,
runs 2 and 3 with `--fresh`). Judge and learner: claude-sonnet-5-5. Chart: `curve-main-6042aa4.png` (run 1).

## Per build (run 1 | run 2 | run 3)

| build | picks | coverage (items passed) | taste picks right | check cards right | chance on taste |
|---|---|---|---|---|---|
| 1 alex-finance | 13 | 2/4 · 2/4 · 2/4 | 1/8 · 2/8 · 2/8 | 4/5 · 4/5 · 4/5 | 35% |
| 2 Lanes (plain Claude, no Ghost picks) | 0 | 0/24 · 0/24 · 0/24 | - | - | - |
| 3 Kiln & Wick | 19 | 4/14 · 7/14 · 5/14 | 3/8 · 2/8 · 3/8 | 6/11 · 5/11 · 7/11 | 37% |
| 4 Tally, Test A | 17 | 4/9 · 4/9 · 4/9 | 2/8 · 1/8 · 1/8 | 7/9 · 7/9 · 7/9 | 27% |
| 5 Tally, Test C | 19 | 1/16 · 1/16 · 4/16 | 2/4 · 2/4 · 2/4 | 8/15 · 7/15 · 8/15 | 27% |

## Totals and the bar

| number | run 1 | run 2 | run 3 | bar (mean) | margin (spread) |
|---|---|---|---|---|---|
| coverage % (all items, workflow skipped) | 16.4 | 20.9 | 22.4 | 19.9 | 6.0 |
| taste picks right % (28 picks) | 28.6 | 25.0 | 28.6 | 27.4 | 3.6 |
| check cards right % (40 picks) | 62.5 | 57.5 | 65.0 | 61.7 | 7.5 |
| lasting items still held at the end % (39 items) | 12.8 | 17.9 | 20.5 | 17.1 | 7.7 |

Same judge with an EMPTY memory (run 1): taste 14.3%, check 57.5%. Memory lifts taste from 14% to 29%, which is still at chance (32%, the average of 1 in n options).

## Does it climb?

No. Coverage goes 50% → 0% (plain build) → 29-50% → 44% → 6-25%. Taste goes 12-25% → 25-38% → 12-25% → 50% (4 picks only).
Check cards fall from 80% to about 50%. What he taught early is mostly gone at the end (13-21% of lasting items held).

## Holes the proof shows (listed, not fixed here)

From the learn result the run records for every noted pick (28 noted picks over builds 1, 3, 4 and 5):

1. Notes on the closing "Satisfied?" card are never learned: that card runs only the quick learn (ghost/fork.py `_record_satisfied`, no
   model call). 6 notes in all: G-11 (build 3), TA-09 (build 4), and 4 of his 8 Test C notes, which hold 12 of the 16 Test C items
   (C-02, C-03, C-05 to C-09, C-12 to C-16).
2. A new line from a note is archived on arrival (`archived-new`, 6 noted picks in builds 4 and 5): most likely the fixed-slot rule in ghost/memory.py: a new line
   enters only when it is stronger than the weakest one in its area (inferred; the run records only the result). TA-08, C-01, C-04 and C-10 are lost this way.
3. A note's ask is refused as "a request is not a dislike" (3 noted picks): G-06's "more innovative", TA-04's "10 variations",
   C-11's "no cut below the hero".
4. His why is not kept: lines have no reason field and are cut to 160 characters (A-02, G-06, G-07, G-09 fail on the why).
5. A lasting taste stays on the project lean (G-05 branding).
6. The memory does not predict his taste picks better than chance (29% against 32%).
7. Build 2 was a plain Claude build: nothing in it reaches Ghost Intel, so its 24 items can only be covered by what other builds taught.
