---
id: control-room
kind: dashboard
source: ghost-intel
tags: [dark, ops, realtime, compact, charts]
domain: [devtools, analytics, ads]
---
Layout: an operations wall: a thin top bar with environment and time range, a row of six compact stat tiles with sparklines, then a 2 by 2 grid of live charts and an alert feed docked on the right; 4/8/12/16/24 px spacing, 8 px radius, everything visible without scrolling on a 1440 px screen.
Type: a compact grotesk (such as Inter or IBM Plex Sans) at 500 for 12 px labels, 600 for 28 px stat values with tabular numbers, a monospace at 400 for timestamps and ids.
Color: graphite #0f1115 background, tiles #171a21, grid lines #262b35, text #e6e9ef, muted #7d8594; chart series in cyan #22d3ee, violet #a78bfa and lime #a3e635; red #f43f5e only for alerts.
Motion: live: sparklines shift left as new points arrive every few seconds, a new alert slides into the feed with a 2 s soft red glow, stat values cross-fade when they change; never animate the whole layout.
Why it is good: dense but calm, it answers "is everything fine?" in one glance; color is reserved for data and alarms, so problems jump out.
