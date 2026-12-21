---
id: shared-element-card-to-page
kind: component
source: ghost-intel
tags: [dark, product-shot, focus, motion, rounded]
domain: [ecommerce, media, productivity]
---
Layout: a phone-width shop (390 px) shown on a black stage: a two-column grid of square product tiles (16 px gap, 20 px radius, the object centered at 60 percent of the tile) with the name and material under each; tapping a tile grows that same tile into the top 55 percent of the detail page, the name moves up to become the page title, and an add button (full width, 56 px tall, pill) settles under it.
Type: a tight grotesk at 600, 32 px for the detail title and 15 px for tile names, 13 px material lines at 400 in grey; tiny uppercase mono labels at 11 px, tracking 12 percent, for state tags such as mode or step.
Color: stage near-black #0b0b0c, app surface light grey #e9e9eb, tiles #d6d6d9 with one dark tile #141416 for the hero item, text #111113 and grey #8b8b90; one electric blue #2f5bff used only for a small dot on the chosen object.
Motion: a shared element transition: the tapped tile scales and moves to its new frame over 420 ms with a spring (no bounce), the other tiles fade to 0 and drift down 12 px in 200 ms, the title and button fade up 8 px 120 ms after the tile lands; back reverses the exact path so the tile returns to its grid slot.
Why it is good: the thing you tapped becomes the next page, so the eye never loses its place and the shop feels like one continuous object instead of a set of hard cuts.
