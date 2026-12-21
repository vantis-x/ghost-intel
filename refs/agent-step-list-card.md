---
id: agent-step-list-card
kind: component
domain: [ai, devtools, productivity]
source: ghost-intel
tags: [dark, cards, mono, guided, numbers]
---
Layout: one rounded dark card: a collapsible header, then five numbered step rows joined by a thin vertical line on the left; each row has a fixed 20 px logo slot, a sentence, and a right-aligned grey meta value (a result count or a time); a footer with a large time estimate and two buttons (white primary, dark ghost secondary).
Type: a grotesk at 500 and 14 px for steps with the search terms or file names inside them in a monospace; grey secondary text at 12 px; the time estimate at 600 and 24 px.
Color: near-black card #111113 on a charcoal page #1c1c1f, line #2c2c30, white text #f4f4f5; the small app logos are the only color.
Motion: steps stream in one by one (180 ms apart), each with a spinner that turns into a check; the line grows down as they arrive; a replay button runs it again.
Why it is good: mono terms inside plain sentences and a thin connector line show agent progress clearly, and a big time estimate beside the action makes the decision easy.
