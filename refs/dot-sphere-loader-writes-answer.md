---
id: dot-sphere-loader-writes-answer
kind: component
source: ghost-intel
tags: [dark, 3d, sparse, motion, monochrome]
domain: [ai, devtools]
---
Layout: one dark rounded card (4 by 3, 28 px radius, inset 48 px in a darker frame) with a single object dead center taking about 35 percent of the card width; nothing else except a tiny caption at the bottom.
Type: when loading ends the dots form one word or a short answer in a rounded sans at 700, about a fifth of the card width; the caption is 12 px at 400 in grey.
Color: frame #0a0a0a, card #121313, dots white #f2f2f2 fading to grey #6b6b6b by depth; no accent at all.
Motion: about 1,600 dots on a soft 3D sphere breathe (radius plus or minus 4 percent, 2.4 s) and wobble while waiting; when the answer arrives each dot flies on its own eased path (600 to 900 ms, staggered by distance) to its place in the word; dragging spins the sphere and a click flips it.
Why it is good: the waiting shape and the result are made of the same dots, so the wait and the answer read as one moment instead of a spinner followed by text.
