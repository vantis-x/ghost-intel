# fieldnote-app: project intent
Rewritten by Ghost Intel from 15 cards, 5 with their notes, their first ask, the finished page. (inferred) = read from their picks, not said by them.
Goal: A single-screen voice notes app for contractors on job sites, to capture spoken notes fast and turn them into tasks and issues (first ask: "a voice notes app for contractors on job sites")
1. Turn what was said into tracked work, so open tasks and issues are easy to see and never lost. Why: Spoken notes only help if the crew can see what still needs doing and where a hazard is open (inferred). Evidence: [e32a1f] "make the hazard like an actual triangle"; [e11519] took punch list tickets with progress.
2. Feel like one polished, inventive product: smooth motion and a restrained, consistent look. Why: He rejected the first page as generic and too mixed in color, and wants a high-quality, cohesive tool (inferred). Evidence: [b4f42b] "you need to get a lot more innovative"; [501e8c] "very smooth hover animations and feel".
3. Make recording the star: one tap or key starts a live, visible capture that can be sent. Why: A contractor on site has busy hands and needs to capture a note in seconds and see it working (inferred). Evidence: [501e8c] "The tap-to-record should be one of the"; [e11519] took the big live recorder over the plain option.
4. Make notes read like a quick, light conversation, not heavy forms. Why: Notes are short spoken moments, so they should feel as easy as texting and be easy to place in time (inferred). Evidence: [19441e] "They should feel almost like an iMessage"; [1983ca] took slim chat bubbles with clear timestamps.
5. Let people see where a job stands and what happened last, at a glance, in plain terms. Why: Switching between sites, the lead needs status in a look, without charts that need decoding (inferred). Evidence: [dacd08] "that little bar graphic, I don't really"; [40f75a] took plain last-note line over bars.
Next unseen thing: Choose what is fast to capture, easy to read in one look and smooth under the cursor, in one consistent look. Cut anything he has to decode.
Still unknown: Does it need to work on a phone as well as a desktop?

## The brand so far (read by code from the finished page, index.html; it serves the intent above, never leads it)
Vibe: A bright concrete-grey work tool with one sharp lime signal, calm smooth motion, and a live recorder as the centerpiece (inferred).
Colors: #d6d5cf (ground), #efeee9 (panel, dink), #161614 (text, dark), #d4f20b (lime), #e4e3dd (panel2), #21211e (dark2).
Type: Space Grotesk (display), Space Mono (mono).
Shape and motion: 50% corners, also 20px; motion mostly 300ms (50 to 1400ms), easing cubic-bezier(.2,.7,.2,1); 7 keyframe animations; respects reduced motion.
Serves the intent: One accent keeps the look cohesive; steady easing gives the polished feel; mono and compact type make notes quick to scan; lime flags open issues and the recorder (inferred).
