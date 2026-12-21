# harbor-dashboard: project intent
Rewritten by Ghost Intel from 15 cards, 4 with their notes, their first ask, the finished page. (inferred) = read from their picks, not said by them.
Goal: A morning dashboard for independent barbers to see their day, their week's money and their clients at a glance, and add a booking fast (first ask: "the screen a barber opens every morning")
1. Keep the barber's eyes on the data: a solid, simple backdrop that eases into the dashboard with no hard cuts. Why: "you're supposed to not take your eyes off the dashboard" (their words). Evidence: [55276d]; [d8d141].
2. The page should feel smooth, alive and dependable: hover feedback, loading that works, nothing that stutters. Why: It is opened every morning, so it has to feel polished and trustworthy (inferred). Evidence: [dd57c6].
3. Show the whole day at a glance, with gaps and unconfirmed bookings easy to spot. Why: A barber starting the day needs to know what is booked, what is shaky and where a slot is free (inferred). Evidence: [7c9a5c]; [6e09aa].
4. Show the week's money and its breakdown together, then a wide chart to read the trend. Why: The barber should grasp how the week is going in one look (inferred). Evidence: [289716]; [48aa7d].
5. Let the barber look at other time ranges and days without leaving the page. Why: Checking last week, a month or another day is part of a morning check-in (inferred). Evidence: [dd57c6]; [4eb362].
6. Every control should look like part of the product, never a default browser widget. Why: Stock controls break the feeling of a made product (inferred). Evidence: [4eb362]; [310fcd].
Next unseen thing: Judge anything new by whether it helps a barber read the day and the money in one glance, stays calm around the data, and feels branded and smooth.
Still unknown: Whether bookings, clients and filters need real saved data or stay sample data.

## The brand so far (read by code from the finished page, index.html; it serves the intent above, never leads it)
Vibe: A calm dark morning desk: near-black ground, a soft mint glow fading in at the top, rounded panels, quick smooth motion (inferred).
Colors: #0b0f12 (background), #12191e (surface), #eef3f2 (text), #5ee0c4 (accent, good), #06201a (accent text), #ff8a6b (second), #ffc65c (warn), #ff6b5b (bad).
Type: SF Pro Display (display), system sans (body), SF Mono (mono).
Shape and motion: 6px corners, also 2px; motion mostly 150ms (100 to 1800ms), easing cubic-bezier(.2,.7,.2,1); 6 keyframe animations; respects reduced motion.
Serves the intent: The quiet ground keeps eyes on the data, the smooth motion makes it dependable, and the branded filters and menus make it feel like one made product (inferred).
