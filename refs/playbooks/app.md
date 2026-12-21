# Apps: what the best ones share, and the schools of thought

What the best ones have in common
- One main job per screen, obvious within a second; the primary action is in the same place on every screen.
- Navigation is stable and shallow: a sidebar or a bottom bar with 4 to 7 places, never both competing.
- Fast feedback: every click shows something within 100 ms (a pressed state, an optimistic update, a skeleton).
- A small consistent system: one type family in 3 to 4 sizes, a 4 or 8 px spacing grid, one radius, one shadow style.
- Real states designed up front: empty (with a first step), loading, error, a lot of data, a single item.
- Copy is short, plain and in sentence case; buttons say what they do ("Send invoice", not "Submit").
- Keyboard and focus work: visible focus rings, Escape closes, Enter confirms; power users get shortcuts.
- Motion explains where things went: panels slide from where they live, items animate into lists, nothing over 300 ms in daily use.

Distinct schools of thought
- Pro workbench: dense lists, three panes, command palette, keyboard first, neutral greys and one accent. For people who live in it all day. (cards: mono-session-tree-console, pill-overflow-browse-table)
- Guided companion: one task per screen, big soft cards, warm color, small rewards. For everyday people and occasional use. (cards: empty-state-pill-tabbar)
- Canvas: the content is the interface (a board, a document, a map); chrome hides until needed. (cards: product-stage-carousel, palette-row-thumbnail-gallery)
- Conversational: a thread or prompt is the main surface, with results as rich cards inside it. (cards: chat-first-home-dark, frosted-three-pane-messenger, themed-window-margin-art)
- Inbox: a queue to clear, with triage actions on every row and a clear "done" moment. (cards: watchlist-pill-sparkline-rows)

By domain
- CRM and productivity: lists, filters and quick edits beat pretty pages; bulk actions matter.
- Health and education: encouragement, progress and gentle pacing; large touch targets.
- Devtools and AI: show what is happening (logs, status, tokens, time); make every long task visible and cancellable.

Making three directions from this
- Build the same main screen with the same real sample data in three schools far apart (for example workbench, companion, canvas).
- Each must be a finished screen at desktop width with real navigation, real rows and a designed empty or detail state.
- Name each after its school so the person picks a way of working, not a color.

Common ways an app looks like a template
- A generic sidebar with ten grey icons, a header with a search bar and an avatar, and a grid of identical cards.
- Modals for everything; tiny 12 px text everywhere; no empty state.
