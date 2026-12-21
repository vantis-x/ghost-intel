---
id: glow-beam-into-node-panel
kind: component
source: ghost-intel
tags: [glow, mono, sparse, focus]
domain: [devtools, ai, analytics]
---
Layout: one tall rounded panel (about 23 percent of the frame width, 70 percent of its height, 20 px radius) centered on a black field; inside, stacked list rows (44 px tall, 12 px radius, 8 px apart) each with a 14 px square checkbox and a truncated name, grouped under small section labels; a 2 px line of light enters from the left edge of the frame at mid height and ends in a small connector dot on the panel's left side, with a matching dark dot on the right side.
Type: monospace at 400, 16 px for row names truncated with an ellipsis; section labels monospace 12 px uppercase with +10 percent tracking in grey.
Color: field #050505; panel a vertical gradient #1a1a1c to #0d0d0e with a 1 px #2a2a2d edge; rows #151517 with a 1 px #242427 edge, text #d8d8da, checkbox fill #8a8a8e; the beam pure white with a soft 40 px bloom at 25 percent; nothing else is bright.
Motion: the beam shoots in from the left in 450 ms (ease-out), the connector dot flashes as it lands, then the rows slide in 6 px and fade in one by one at 60 ms intervals as if the data arrived through the line.
Why it is good: a single white line against many muted rows says exactly where to look and shows data flowing into a node, with no color and no labels needed.
