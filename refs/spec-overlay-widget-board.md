---
id: spec-overlay-widget-board
kind: component
source: ghost-intel
tags: [light, bento, soft-shadows, technical, rounded]
domain: [productivity, devtools, other]
---
Layout: a 4-column masonry of white widget cards (music, travel, weather, map, inbox, note, timer, activity, news, next event), each with a 12 px grey label 12 px above it; a floating segmented control at top center with three tabs (widgets, specs, motion) and a theme toggle; in the specs tab the board blurs and one card comes forward with pink and blue measure lines showing its width, height, padding and corner radius in px.
Type: a neutral grotesk; card titles at 600 and 15 px, meta at 13 px grey, big thin figures at 200 and 48 px for time and temperature, one serif italic at 26 px for a written note, measure labels in a monospace at 11 px on small colored tags.
Color: page #f4f4f3, cards #ffffff with a 28 px radius and a soft shadow (0 8 px 24 px at 6 percent black), text #141414, grey #8a8a8a; each card earns one saturated spot only: sky gradient #5aa0f0 to #9cc8ff for weather, navy #172554 for the timer, a red live dot #ef4444, a green on-time pill #22c55e; measure lines pink #ff4d8d and blue #3b82f6.
Motion: switching to specs blurs the board 8 px over 300 ms while one card scales to 1.04 and the measure lines draw outward from the card edges in 250 ms; in the motion tab every card moves on the same spring (stiffness 300, damping 30) so the set feels like one family.
Why it is good: very different widgets share one radius, one shadow and one focal element per card, and putting the measurements on top of the real component shows the system is designed, not guessed.
