# Premium: what separates a made page from generic AI output

Read this before any option. Each pattern: the rule, how to do it (numbers), and the generic thing it replaces.

## 1. One loud size, then quiet (type scale)
- Rule: one element per screen is far bigger than everything else; the rest sits in two or three small, close sizes.
- How: a hero of 64 to 120 px (or a numeral of 160 px+) at weight 500 to 600 with tracking -2% to -4% and line height 0.95 to
  1.05; body 15 to 18 px at 1.5; labels 11 to 13 px, often caps with +6% to +12% tracking or mono. Ratio hero:body of 4:1 or more.
- Replaces: five sizes from 14 to 40 px that are almost the same, every heading bold 700, default tracking.

## 2. Two families with jobs (type pairing)
- Rule: a display face for the voice, a plain face for the work, and mono only for numbers, code and tiny labels.
- How: a serif or a tight grotesk for headlines; a neutral sans for UI; tabular numerals on every figure that changes.
  At most 3 weights in the whole page (for example 400, 500, 600). Italics only for one emphasised word, never a paragraph.
- Replaces: one sans for everything at 400 and 700, or a "fun" font in the body.

## 3. A spacing scale, and density by choice (rhythm)
- Rule: every gap is a step of one scale, and the page chooses airy OR dense per zone on purpose.
- How: steps 4 / 8 / 12 / 16 / 24 / 32 / 48 / 64 / 96 / 160 px. Sections 96 to 160 px apart on marketing pages; tool rows
  32 to 40 px tall with 8 to 12 px padding. Related things 8 px apart, groups 24 px, sections 96 px: the gap says the grouping.
  Text blocks never wider than 60 to 72 characters.
- Replaces: 20 / 30 / 50 px gaps picked by eye, every section the same height, every card 24 px padding.

## 4. A colour budget with one accent (colour restraint)
- Rule: neutrals do 90% of the work; one accent marks the action and the one thing that matters on each screen.
- How: page, surface and line in one temperature (warm cream #f5f0e6 / #ebe4d6 / #d9cfbd, or cool near-black #0b0c0e /
  #16181c / #24272d); text at 92% and 60% contrast; one accent (for example signal orange #ff5a1f, acid lime #c6f432, cobalt
  #2f5bff) used on the primary button, the active state and at most one word or number per screen. Data colours (green #1fb84a
  for up, red-orange #f04e1a for down) only on data.
- Replaces: indigo to violet to pink gradients everywhere, a different colour per card, grey #6b7280 on white for all text.

## 5. Depth earned, not sprayed (shadow, glass, borders)
- Rule: pick ONE depth language per page: hairlines, or one soft shadow, or a hard offset shadow, or glass over a real image.
- How: hairlines 1 px at 8% to 12% of the text colour; soft shadow 0 1px 2px + 0 12px 32px at 6% to 10% alpha, only on things
  that float (menus, the product shot); a hard offset shadow 4 to 6 px down-right in the accent with no blur for a print feel;
  glass only over a photo or a gradient that shows through (blur 16 to 24 px, a 1 px inner highlight at 20% white).
- Replaces: every card with a big grey drop shadow AND a border AND glass AND a gradient.

## 6. Background life without noise (texture)
- Rule: the ground breathes a little: grain, dither, a dot or line grid, a corner glow, or one 3D object. Never two at once.
- How: film grain 3% to 6% opacity, fixed, not animated; a dot grid of 1 to 2 px dots on a 24 px pitch at 6% to 10%; a single
  radial glow from one corner (600 to 900 px, accent at 15% to 25% to transparent); halftone or dither used on ONE image,
  printed in two colours (ink plus paper), never on text. Keep 60% of the frame calm so the content reads first.
- Replaces: a flat #ffffff page, or a moving blob gradient behind every section.

## 7. The hero is a made thing
- Rule: the first screen shows something built: the product itself, a diagram of how it works, an object, a real photo.
- How: a real product screen at 70% to 90% of the content width, cropped by the fold or tilted 8 to 12 degrees, with real
  labels and real numbers; or a flow diagram with 3 to 7 labelled boxes; or one lit object (3D render, macro photo, statue in
  two-tone halftone) taking 40% to 60% of the frame. Headline 4 to 9 words beside or above it, never more than two lines.
- Replaces: a centered headline over a purple gradient with two buttons and nothing else; stock blobs; floating abstract cards.

## 8. Brand without seams
- Rule: one mark, one accent, one corner radius, one texture, one icon stroke, carried into every section and the footer.
- How: radius from one set (0, or 6 / 12, or full pills; not all three); icons in one 1.5 px stroke family; the same label
  style (caps, mono, or a numbered "01" tag) heads every section; the footer reuses the hero's ground or turns into a giant
  wordmark 20vw wide; the favicon, empty states and loading state use the mark too.
- Replaces: a page where every section looks like a different template stitched together.

## 9. Motion that explains
- Rule: every animation shows order, cause or the product working. If removing it loses nothing, remove it.
- How: entrances 300 to 600 ms, ease-out (cubic-bezier(.2,.7,.2,1)), stagger 40 to 80 ms, move 8 to 16 px, once per load;
  hover 120 to 200 ms; a product demo that types, clicks and updates real values in a 6 to 12 s loop; numbers that count up
  once; lines that draw in the direction of the flow. Respect reduced motion.
- Replaces: everything fading up at once, infinite floating blobs, bounce on every button, parallax for its own sake.

## 10. Components that feel designed
- Buttons: 40 to 48 px tall, 16 to 20 px side padding, label 14 to 15 px weight 500; primary solid accent or ink, secondary a
  1 px outline or plain text with an arrow; a pressed state (translate 1 px or scale .98). Never two equal-weight primaries.
- Cards: content first, chrome last; 12 to 20 px radius; a small label 12 px caps above a big value; no icon tile on every card.
- Tables and lists: 36 to 44 px rows, hairline dividers, right-aligned tabular numbers, a status pill only where status matters.
- Pills and tags: 22 to 28 px tall, 10 to 12 px text, a 6 px dot in the status colour rather than a fully coloured pill.
- Inputs: 44 to 52 px tall, the button inside the field on the right, a real placeholder example, a visible focus ring 2 px.
- Empty states: one line of what goes here, one action, and a small drawing or the product mark; never a sad face and three paragraphs.
- Replaces: default component-kit look: same rounded-lg card, same blue button, icon in a pastel circle on everything.

## 11. Copy with a voice
- Rule: say what it does in plain words a person would say out loud, with one concrete number or noun.
- How: headline 4 to 9 words naming the outcome (two short sentences: the action, then the result); subline one
  sentence of 15 to 25 words with a specific detail; buttons are verbs on the object ("Start a project", "Copy the command");
  proof is a real number, a named group or a short quote with a face.
- Replaces: "Unlock the power of", "Revolutionize your workflow", "Seamless", "Supercharge", "Elevate", "Not just X, it's Y".

## 12. Finishing details that read as human intent
- A thin announcement strip on top (32 to 36 px) with one real piece of news and an arrow.
- Small caps or mono section labels numbered 01, 02, 03 only when the order means something.
- Real-looking data: odd numbers ($418.06, 0.0312 shares), real dates, names of the right length.
- Optical fixes: numbers tabular, quotes hung, the headline's last line not a single word, icons nudged to the text baseline.
- One unexpected crafted moment: a cursor that becomes a label, a sound toggle, a footer scene, a hover that reveals the spec.
- Keyboard hints (a 20 px key cap) beside actions in tools; a visible focus ring everywhere.

## 13. Composition moves the library keeps repeating
- Near-black is never #000: tint it (#0b0b0c, #0f1210 green, #160c0a warm) and set type in off-white #f1efe9, not #fff.
- Colour lives inside the picture, not the chrome: grey #111 to #1b1b1b panels, colour only in the product, chart or photo.
- Grey before black in one headline: first line at #8a8a8a, last line in full ink, so the key phrase lands with no colour.
- The product shot straddles the seam: about half of it overlaps the next section, so the hero flows into the page.
- Empty space as a statement: leave 40% to 50% of a frame empty on purpose; one object at about 35% of the frame.
- Decoration stays out of the reading column: pattern or art only in the outer 20% margins; the 640 px text column stays clean.
- One material used three ways: the same dither, halftone or grain as headline fill, background and section edge.
- A series keeps one frame: slides or posts keep every position and swap only the base colour and the picture.

## Tells of AI slop (remove on sight, with the fix)
- Indigo to violet or purple to pink gradient behind the hero -> one ground colour plus grain or one corner glow.
- Gradient-filled headline text -> solid ink; colour one word with the accent at most.
- Three equal feature cards, each an icon in a pastel circle, a title and two lines -> one large feature with the real
  product, then a dense list or a table of the rest.
- Emoji as icons or bullets -> one stroke icon family, or none.
- Glowing pulsing status dots and spinners everywhere -> a still 6 px dot; motion only when something is actually live.
- "Trusted by thousands", invented stats rows (10x, 99.9%, 24/7) -> a real number with a unit and a source, or nothing.
- Kicker label above every heading -> labels only where they carry information.
- Everything centered -> left-align text blocks; centre only a short hero or one closing line.
- Every card rounded 24 px with a big shadow -> one radius scale, hairlines or one shadow language (pattern 5).
- Glassmorphism over a flat colour -> glass only over a real image, or a solid surface.
- Serif italic emphasis or a highlighted keyword in every headline -> one emphasis per page.
- Pills and badges on everything ("New", "AI", "Beta") -> at most one badge per screen.
- Grey body text below 4.5:1 contrast -> text at 60% or more of the ink colour.
- Default Inter at 400/700 with no tracking change -> a chosen display face, tracked tight, two or three weights.
- Copy voice: "Unlock", "Seamless", "Supercharge", "Elevate", "Not just X, it's Y", em dash flourishes -> plain verbs and a number.
- Placeholder content ("Lorem", "John Doe", round numbers 100 / 1,000) -> believable specific content.
- Sections of identical height and layout -> vary: one full-bleed, one dense, one quiet, one with the product.
