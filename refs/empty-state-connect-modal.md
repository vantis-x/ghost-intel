---
id: empty-state-connect-modal
kind: component
domain: [productivity, crm, ai]
source: ghost-intel
tags: [dark, minimal, illustrated, mono, panels]
---
Layout: a centered 560 px modal on a near-black page with faint vertical guide lines 1 px wide every 240 px: a header row (title, grey subtitle, a monospace chunk counter, a filter icon and a close icon), a boxed 180 px tall illustration panel, a centered status title with one sentence and two pill buttons, a bordered list of four source rows (icon tile, name, one-line meta, a right-aligned count and a Connect button), and a monospace footer with totals and a Reset button; confirmation toasts stack 16 px under the modal.
Type: a grotesk at 500 and 15 px for titles, muted grey at 13 px for meta, uppercase monospace at 11 px with +8 percent tracking for counts, status badges and the footer; tabular figures everywhere so counts do not jump.
Color: page #0c0c0d, modal #141416, panels #18181a, thin outlines #2e2e31, white text, grey #8a8a90; in the empty state there is no hue at all and the illustration is 1 px white line art at 50 percent; color only arrives with success: green badges #34d399 on #0f2a1f, and the wires in the illustration turn cyan #22d3ee fading to pink #f472b6.
Motion: pressing Connect turns the button into a spinner, then the row swaps it for a green CONNECTED badge with a 200 ms crossfade; at the same time one wire in the isometric illustration lights from the source node to the center stack over 600 ms, the header counter climbs to the new total over 800 ms, and a toast slides up 12 px and fades in; the line art draws itself once when the modal opens.
Why it is good: grey while empty and colored once done makes progress something you feel, not something you read, and counters plus toasts confirm each step without leaving the modal.
