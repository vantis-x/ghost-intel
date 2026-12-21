---
id: grayscale-heatmap-tooltip
kind: component
domain: [analytics, health, productivity]
source: ghost-intel
tags: [dark, monochrome, charts, minimal, cards]
---
Layout: a tall rounded dark card: small logo, a numbered pill, a big title, a one-line caption, then a year heatmap of rounded 12 px squares (weeks by days) with month labels; a dark tooltip with a big number and small caption on hover.
Type: a light grotesk at 300 and 36 px for the title, caption at 14 px grey, grid labels at 10 px; tooltip number at 600 and 22 px.
Color: pure grayscale: card #161616, empty cells #222222, cells stepping through #3a3a3a, #6b6b6b, #a3a3a3 to #f0f0f0 for intensity; no hue at all.
Motion: hovering a cell lifts it 2 px with a 1 px white outline and opens the tooltip in 150 ms; on load the cells fill in week by week.
Why it is good: intensity shown by lightness only keeps the chart calm and premium, and the tooltip gives detail without clutter.
