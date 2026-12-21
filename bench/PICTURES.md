# How the option pages look

Taken offscreen with a renderer that is not part of this kit; no window was opened. Each page sat
in a frame exactly 1440 x 900 or 375 x 800, so the page itself was that wide. The dark surround is
the renderer's backdrop, not part of the page. One page from one fork of each kind of screen piece
is shown.

## Laptop, 1440 wide

`pictures/<kind>-1440-after.png` for button, empty-state, form-field, message-or-toast, nav-item,
page-title-or-header, stat-card and table-row.

## Phone, 375 wide

- `pictures/phone-375-1-after.png`: button, empty state, form field
- `pictures/phone-375-2-after.png`: saved message, side menu entry, page heading
- `pictures/phone-375-3-after.png`: number cards, list rows

## Before and after

| Before | After | What changed |
|---|---|---|
| `phone-375-2-before.png` | `phone-375-2-after.png` | the saved message covered the page title; it now sits at the bottom |
| `phone-375-3-before.png` | `phone-375-3-after.png` | "2 pages" broke onto two lines; list status words now fit the screen |
| `phone-375-1-before.png` | `phone-375-1-after.png` | wording rewritten |
| `form-field-1440-before.png` | `form-field-1440-after.png` | "Designation of task" is gone |

## What was and was not checked

- **Shown here:** 8 of the 144 option pages, one per kind of screen piece, at 1440 and at 375 wide.
- **Not checked:** the layout of the other pages at either width. Nothing in this folder looks for
  content wider than the page, text spilling out of its box, or one thing covering another.
  `check.py` reads the page files; it does not draw them.
- **To check a page yourself:** open it from `forks/` in any browser and set the window to the width
  you care about.

These pictures are of the pages at the time they were taken. If `build.py` changes they are out of
date, and nothing in this folder retakes them.
