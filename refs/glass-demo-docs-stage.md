---
id: glass-demo-docs-stage
kind: component
source: ghost-intel
tags: [dark, glass, sidebar, code, structured]
domain: [devtools]
---
Layout: a three-column docs shell framed by 1 px vertical rules with a 6 px circle where each rule meets the top bar: a 240 px left list (framework links with Soon labels, component links with small Updated badges, a What's new pill at the foot), an 820 px article, a 220 px on-this-page rail; the article opens with a mono kicker, a title, a one-line promise, two small buttons, then a big 24 px-radius demo stage with a faint grid and a Play pill, then a two-column grid of demo cards each with a one-line caption.
Type: a grotesk at 700, 44 px for the title, 400 at 17 px for body in grey; mono at 13 px for the kicker and labels; badges at 500, 11 px.
Color: shell #0c0c0d, stage #141415, rules #1f1f22, text #ededed and #8b8b90, badges blue #3b82f6 on #1e2a44; color appears only inside the demos (orange, blue, green behind the glass).
Motion: each demo control bends and magnifies what is behind it when pressed or dragged, eased back with a spring (stiffness 300, damping 20); the stage grid warps under the pointer; Play starts a 6 s scripted run.
Why it is good: giving every component its own dark stage and a plain sentence about what it does lets the one effect shine, while the docs shell stays quiet and practical.
