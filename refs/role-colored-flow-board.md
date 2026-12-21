---
id: role-colored-flow-board
kind: component
domain: [ai, devtools, analytics]
source: ghost-intel
tags: [dark, dense, mono, technical, grid]
---
Layout: a dark board on a faint 24 px grid: a dashed goal box at the top, one large rounded lead box in the center, a row of four worker boxes below with small check diamonds, red dashed arrows looping back on failure, and a folder tree panel at the bottom.
Type: a monospace everywhere at 12 to 13 px; small caps labels in dim grey; bold title text at 15 px inside the lead box.
Color: near-black #0b0c0e, grid #16181b, orange #ff8a3d for the lead node, mint green #4ade80 for workers, red #ef4444 dashed lines for failure paths, white only for the checks.
Motion: a pulse travels along each edge as work moves; a worker box flashes red and the dashed arrow animates back when a step fails, then turns green when it passes.
Why it is good: color by role (orange lead, green workers, red retry) plus thin outlined boxes makes a dense flow readable at a glance.
