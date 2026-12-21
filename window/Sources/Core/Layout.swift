import CoreGraphics

/// Where the cards go. Pure math, no window code. Origin is TOP-LEFT of the display, y grows down.
/// Grid rules: 1 = one centered card, 2 = side by side, 3 = one row of three, 4 = 2 by 2.
/// Each card has a small number TAB above its top-left corner, outside the page content.
enum Layout {
    static let viewportW: CGFloat = 1280      // each variant is laid out as if on a 1280 px wide page
    static let aspect: CGFloat = 0.625        // 1280 x 800, same for every card
    static let margin: CGFloat = 48           // outer margin: left, right, bottom
    static let gap: CGFloat = 28
    static let tabSize = CGSize(width: 30, height: 22)
    static let noneSize = CGSize(width: 240, height: 56)
    static let noneGap: CGFloat = 20          // between the cards and the None control
    static let bannerHeight: CGFloat = 72    // the "Deciding: ..." strip above the cards
    static let bannerGap: CGFloat = 20
    static let defaultSafeTop: CGFloat = 40   // menu bar height when the caller does not know

    static func columns(count n: Int) -> Int { n == 4 ? 2 : n }

    /// The room the card grid has to fit in, and how many columns and rows it uses.
    static func limits(display: CGSize, count n: Int, safeTop: CGFloat = defaultSafeTop)
        -> (cols: Int, rows: Int, top: CGFloat, availW: CGFloat, availH: CGFloat) {
        let cols = columns(count: n)
        let rows = (n + cols - 1) / cols
        let top = max(margin, safeTop + 16)
        let extraH = bannerHeight + bannerGap + CGFloat(rows) * tabSize.height + CGFloat(rows - 1) * gap + noneGap + noneSize.height
        return (cols, rows, top, display.width - 2 * margin - gap * CGFloat(cols - 1), display.height - top - margin - extraH)
    }

    /// The widest card that fits (before rounding down to whole points).
    static func maxCardWidth(display: CGSize, count n: Int, safeTop: CGFloat = defaultSafeTop) -> CGFloat {
        let l = limits(display: display, count: n, safeTop: safeTop)
        return min(l.availW / CGFloat(l.cols), l.availH / (aspect * CGFloat(l.rows)))
    }

    /// Card (page content) rectangles in shown order, left to right then next row.
    static func cards(display: CGSize, count n: Int, safeTop: CGFloat = defaultSafeTop) -> [CGRect] {
        guard n >= 1 else { return [] }
        let W = display.width, H = display.height
        let l = limits(display: display, count: n, safeTop: safeTop)
        let cols = l.cols, rows = l.rows, top = l.top
        var w = maxCardWidth(display: display, count: n, safeTop: safeTop)
        w = w.rounded(.down)
        let h = (w * aspect).rounded(.down)
        let groupH = bannerHeight + bannerGap + CGFloat(rows) * (h + tabSize.height) + CGFloat(rows - 1) * gap + noneGap + noneSize.height
        let y0 = (top + (H - margin - top - groupH) / 2).rounded()
        let rowW = CGFloat(cols) * w + CGFloat(cols - 1) * gap
        let left = ((W - rowW) / 2).rounded()
        var out: [CGRect] = []
        for i in 0..<n {
            let r = i / cols, c = i % cols
            out.append(CGRect(x: left + CGFloat(c) * (w + gap),
                              y: y0 + bannerHeight + bannerGap + CGFloat(r) * (h + tabSize.height + gap) + tabSize.height, width: w, height: h))
        }
        return out
    }

    /// The question strip: same width as the card group, right above the first row's tabs.
    static func banner(cards: [CGRect]) -> CGRect {
        guard let minX = cards.map({ $0.minX }).min(), let maxX = cards.map({ $0.maxX }).max(),
              let top = cards.map({ $0.minY - tabSize.height }).min() else { return .zero }
        return CGRect(x: minX, y: top - bannerGap - bannerHeight, width: maxX - minX, height: bannerHeight)
    }

    static let markIconSize: CGFloat = 30                 // the ghost icon, left of the words
    static let markIconGap: CGFloat = 11
    static let markSize = CGSize(width: markIconSize + markIconGap + 104, height: 40)   // ghost icon + VANTIS over GHOST INTEL, left end of the strip
    static let markInset: CGFloat = 28
    static let textGap: CGFloat = 24

    /// The Vantis brand mark: left end of the strip, vertically centered.
    static func brandMark(in banner: CGRect) -> CGRect {
        CGRect(x: banner.minX + markInset, y: banner.midY - markSize.height / 2, width: markSize.width, height: markSize.height)
    }

    /// Where DECIDING + the question go: centered on the strip, inset the same on both sides so the mark never touches it.
    static func bannerText(in banner: CGRect) -> CGRect {
        let inset = markInset + markSize.width + textGap
        return CGRect(x: banner.minX + inset, y: banner.minY, width: max(0, banner.width - 2 * inset), height: banner.height)
    }

    /// The number tab: sits ABOVE the card's top edge, at its left corner. Never over the page.
    static func tab(for card: CGRect) -> CGRect {
        CGRect(x: card.minX, y: card.minY - tabSize.height, width: tabSize.width, height: tabSize.height)
    }

    // ---- the note (`--note` only) ----
    static let addNoteSize = CGSize(width: 168, height: 36)     // the pill on the hovered card
    static let addNoteInset: CGFloat = 14                       // its distance from the card's bottom edge
    static let alwaysHintSize = CGSize(width: 376, height: 34)  // the box of the always-on hint
    static let alwaysHintGap: CGFloat = 160                     // never further than this from None, so the eye finds it
    static let alwaysHintMinGap: CGFloat = 12                   // and never closer than this
    static let noteInset: CGFloat = 12                          // the field's distance from its card's left, right and bottom
    static let notePadX: CGFloat = 16
    static let notePadY: CGFloat = 14
    static let noteLineHeight: CGFloat = 20                     // one line of 16 pt text
    static let noteRadius: CGFloat = 12
    static let noteLabelWidth: CGFloat = 108                    // "This one, but" and the space after it
    static let noteTrailingWidth: CGFloat = 200                 // "Return to send, Esc to cancel"
    static let noteTrailingGap: CGFloat = 14
    static let noteTypingMin: CGFloat = 360                     // less room than this beside the label: words go below it
    static let noteHeaderHeight: CGFloat = 20                   // narrow card: the row holding the label and the keys
    static let noteHeaderGap: CGFloat = 6

    /// "Add a note": inside the hovered card, bottom centre.
    static func addNotePill(for card: CGRect) -> CGRect {
        CGRect(x: (card.midX - addNoteSize.width / 2).rounded(), y: card.maxY - addNoteInset - addNoteSize.height,
               width: addNoteSize.width, height: addNoteSize.height)
    }
    /// The always-on hint: same row as None, off to its right, ending within the card group. On a small screen with no
    /// room for that, it reaches past the group rather than touch None.
    static func alwaysHint(display: CGSize, cards: [CGRect], later: CGRect = .zero) -> CGRect {
        guard let right = cards.map({ $0.maxX }).max() else { return .zero }
        let n0 = noneControl(display: display, cards: cards)
        let none = later != .zero && later.minX > n0.maxX ? later : n0          // Decide later right of None: the hint starts after it
        return CGRect(x: max(min(none.maxX + alwaysHintGap, right - alwaysHintSize.width), none.maxX + alwaysHintMinGap), y: (none.midY - alwaysHintSize.height / 2).rounded(),
                      width: alwaysHintSize.width, height: alwaysHintSize.height)
    }
    /// Is the field wide enough for label, words and keys in one row? If not, the words get their own rows below.
    static func noteOneRow(width: CGFloat) -> Bool {
        width - 2 * notePadX - noteLabelWidth - noteTrailingWidth - noteTrailingGap >= noteTypingMin
    }
    private static func noteHeader(width: CGFloat) -> CGFloat { noteOneRow(width: width) ? 0 : noteHeaderHeight + noteHeaderGap }
    /// The field's height for this many lines of text: grows from one line to `Note.maxLines`, then stays.
    static func noteHeight(lines: Int, width: CGFloat) -> CGFloat {
        2 * notePadY + noteHeader(width: width) + CGFloat(min(max(lines, 1), Note.maxLines)) * noteLineHeight
    }
    /// The note field: INSIDE the chosen card, along its bottom edge, so it never covers another card. It grows upward.
    static func noteLine(for card: CGRect, lines: Int = 1) -> CGRect {
        let w = card.width - 2 * noteInset
        let h = noteHeight(lines: lines, width: w)
        return CGRect(x: card.minX + noteInset, y: card.maxY - noteInset - h, width: w, height: h)
    }
    /// Where the typed words go: between the label and the keys, or under them on a narrow card.
    static func noteText(in line: CGRect) -> CGRect {
        let one = noteOneRow(width: line.width), header = noteHeader(width: line.width)
        let x = line.minX + notePadX + (one ? noteLabelWidth : 0)
        let right = line.maxX - notePadX - (one ? noteTrailingWidth + noteTrailingGap : 0)
        return CGRect(x: x, y: line.minY + notePadY + header, width: max(0, right - x),
                      height: max(0, line.height - 2 * notePadY - header))
    }

    static let pad: CGFloat = 12              // clear room round each window for the rise and the 1.01 lift

    /// The window frame for one card: its tab plus its content, plus `pad` all round (nothing drawn there at rest).
    static func window(for card: CGRect) -> CGRect { card.union(tab(for: card)).insetBy(dx: -pad, dy: -pad) }
    static func bannerWindow(for banner: CGRect) -> CGRect { banner.insetBy(dx: -pad, dy: -pad) }

    /// The small "None of these" control: centered under the cards.
    static func noneControl(display: CGSize, cards: [CGRect]) -> CGRect {
        guard let bottom = cards.map({ $0.maxY }).max(), let minX = cards.map({ $0.minX }).min(),
              let maxX = cards.map({ $0.maxX }).max() else { return .zero }
        return CGRect(x: ((minX + maxX) / 2 - noneSize.width / 2).rounded(), y: bottom + noneGap,
                      width: noneSize.width, height: noneSize.height)
    }

    // ---- a refine round: "This is it" left of None, and the earlier picks at the left end of that row ----
    static let doneGap: CGFloat = 16
    static let historyHeight: CGFloat = 34
    static let historyMinWidth: CGFloat = 160          // narrower than this, the strip is not drawn
    static let historyRowGap: CGFloat = 12             // when it moves to its own row under the buttons
    /// "This is it": same size as None, just left of it, on the same row.
    static func doneControl(display: CGSize, cards: [CGRect]) -> CGRect {
        let none = noneControl(display: display, cards: cards)
        return CGRect(x: none.minX - doneGap - noneSize.width, y: none.minY, width: noneSize.width, height: noneSize.height)
    }
    /// "Decide later": same size as None, on the same row, left of None (left of "This is it" in a refine round), so the note hint
    /// keeps its place right of None and never runs off a laptop screen.
    /// In a refine round it goes RIGHT of None instead (the note hint moving after it) when left of This is it would leave no room
    /// for the EARLIER strip, neither on the button row nor on a row of its own, and the hint still fits on screen that way.
    static func laterControl(display: CGSize, cards: [CGRect], done: Bool = false) -> CGRect {
        let anchor = done ? doneControl(display: display, cards: cards) : noneControl(display: display, cards: cards)
        let left = CGRect(x: anchor.minX - doneGap - noneSize.width, y: anchor.minY, width: noneSize.width, height: noneSize.height)
        guard done, historyRect(display: display, cards: cards, stop: left) == .zero else { return left }
        let none = noneControl(display: display, cards: cards)
        let right = CGRect(x: none.maxX + doneGap, y: none.minY, width: noneSize.width, height: noneSize.height)
        let hint = alwaysHint(display: display, cards: cards, later: right)
        return hint.maxX <= display.width - margin / 2 ? right : left
    }
    /// The queue line ("2 MORE WAITING", "Next: blog, docs"): the right end of the strip, mirroring the brand mark at the left.
    static func queueText(in banner: CGRect) -> CGRect {
        CGRect(x: banner.maxX - markInset - markSize.width - 20, y: banner.minY, width: markSize.width + 20, height: banner.height)   // ends 4 px short of the question area
    }
    /// The history strip: from the card group's left edge to just before the buttons, centred on their row. .zero when too narrow.
    static func historyStrip(display: CGSize, cards: [CGRect], done: Bool, later: Bool = false) -> CGRect {
        var stop = done ? doneControl(display: display, cards: cards) : noneControl(display: display, cards: cards)
        if later {
            let l = laterControl(display: display, cards: cards, done: done)
            if l.maxX <= stop.minX { stop = l }                // only when it sits left of the others
        }
        return historyRect(display: display, cards: cards, stop: stop)
    }
    /// The strip ending before `stop` (the leftmost button), or on its own row under the buttons, or .zero when neither fits.
    private static func historyRect(display: CGSize, cards: [CGRect], stop: CGRect) -> CGRect {
        guard let left = cards.map({ $0.minX }).min() else { return .zero }
        let w = stop.minX - 24 - left
        if w >= historyMinWidth {
            return CGRect(x: left, y: (stop.midY - historyHeight / 2).rounded(), width: w, height: historyHeight)
        }
        // the button row is full (a refine round with Decide later on a laptop): its own row just under the buttons, as wide as the
        // card group, when that row still fits on screen above the bottom margin
        guard let right = cards.map({ $0.maxX }).max() else { return .zero }
        let r = CGRect(x: left, y: stop.maxY + historyRowGap, width: right - left, height: historyHeight)
        return r.maxY <= display.height - margin / 2 && r.width >= historyMinWidth ? r : .zero
    }

    /// Index of the card under a point, or -1.
    static func cardIndex(at p: CGPoint, cards: [CGRect]) -> Int {
        for (i, c) in cards.enumerated() where c.contains(p) { return i }
        return -1
    }
}
