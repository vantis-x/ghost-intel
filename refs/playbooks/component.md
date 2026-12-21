# Components: what the best ones share, and the schools of thought

What the best ones have in common
- A component is one idea in one frame: a card, a modal, a chart, a slide. It makes sense with nothing around it.
- One bright thing. A single white button, one accent hue or one colored badge marks the action that matters.
- A fixed template that repeats: the same slot sizes (a 20 px icon slot, 24 px gaps), so a set of five or forty looks like one family.
- Type pairs a plain sans for sentences with a monospace for the exact things (file names, coordinates, counts), in 3 or 4 sizes from 10 to 40 px.
- Color is restrained: dark card on a slightly lighter page, one line color, color used only for roles or status.
- Hierarchy through size and weight, not boxes: a big title (36 to 56 px), a small grey caption, tiny labels.
- The motion is the demo: steps stream in 180 ms apart, a command types out, a tooltip follows the cursor. It plays once and can be replayed.
- States are designed: an empty state with one line and one next step, a hover detail, a dimmed "more" item.
- It is built from simple parts: boxes, lines, dots and rows that can be rebuilt in plain markup.

Distinct schools of thought
- Dark agent card: a calm dark panel showing work in progress, with one decision at the end. (cards: agent-step-list-card, approval-in-terminal, empty-state-connect-modal, glow-beam-into-node-panel)
- Diagram as the product: boxes and arrows, colored by role, that explain a process at a glance. (cards: role-colored-flow-board, sketchy-pastel-flowchart, logo-quadrant-map, colored-path-decision-tree, loop-on-a-timeline-diagram, one-filled-quadrant-matrix)
- Lesson or story row: a repeated card with a picture first, words second and a takeaway last. (cards: concept-card-row, paper-carousel-slide, serif-name-profile-tile)
- Premium tile: tactile, glowing objects arranged around an empty center. (cards: clay-icon-orbit)
- Quiet data: a chart that uses lightness alone and gives detail only on hover. (cards: grayscale-heatmap-tooltip)
- Docs header: a warm dark canvas with a label, title and clamped description. (cards: warm-black-docs-header, glass-demo-docs-stage)
- Motion as the feature: a card that becomes the page, dots that wait and then spell the answer. (cards: shared-element-card-to-page, dot-sphere-loader-writes-answer)
- The spec shown: a widget board that blurs and draws its own measurements. (cards: spec-overlay-widget-board)

Making three directions from this
- Pick three schools that differ in mood (for example dark agent card, hand-drawn diagram, lesson row), and put the same real content in each.
- Show the component at real size and with its best state: the moment mid-animation, the hover, the approval prompt.
- Keep one accent per direction and say what it marks.

Common ways a component looks like a template
- Three identical cards with an icon in a pastel circle, a title and two lines of text.
- A chart in rainbow colors with a legend that nobody can match to the marks.
- A modal with a generic stock illustration, a gradient button and no empty state.
- Drop shadows and glow on every box, so nothing stands out.
- Placeholder labels such as "Item one" that make it clear nobody wrote real copy.
