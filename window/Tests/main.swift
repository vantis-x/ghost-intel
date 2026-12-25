import CoreGraphics
import Foundation

var failures = 0, count = 0
func check(_ ok: Bool, _ name: String, _ detail: @autoclosure () -> String = "") {
    count += 1
    if !ok { failures += 1; print("FAIL  \(name) \(detail())") }
}
func near(_ a: Double, _ b: Double, _ tol: Double = 0.5) -> Bool { abs(a - b) <= tol }

// ---------- layout on the user's real display: 3440 x 1440 ----------
let display = CGSize(width: 3440, height: 1440)
let menuBar: CGFloat = 40
func checkLayout(_ size: CGSize, _ n: Int, label: String) {
    let cards = Layout.cards(display: size, count: n)
    let none = Layout.noneControl(display: size, cards: cards)
    let banner = Layout.banner(cards: cards)
    let screen = CGRect(origin: .zero, size: size)
    let inner = screen.insetBy(dx: Layout.margin, dy: Layout.margin)
    check(cards.count == n, "\(label): returns \(n) cards")
    check(Layout.bannerWindow(for: banner).minY >= menuBar && screen.contains(Layout.bannerWindow(for: banner)), "\(label): strip window with room to move stays under the menu bar")
    check(banner.minY >= menuBar, "\(label): question strip is below the menu bar", "\(banner)")
    check(screen.contains(banner) && screen.contains(none), "\(label): strip and None control on screen")
    check(none.maxY <= size.height - Layout.margin + 0.5, "\(label): None control keeps the bottom margin", "\(none)")
    check(!banner.intersects(none), "\(label): strip does not touch None control")
    // the Vantis mark and the centered question text, both on the strip, for every count
    let mark = Layout.brandMark(in: banner), text = Layout.bannerText(in: banner)
    check(banner.contains(mark), "\(label): VANTIS / GHOST INTEL mark sits inside the strip", "\(mark)")
    check(banner.contains(text) && text.width > 0, "\(label): question area sits inside the strip", "\(text)")
    check(!mark.intersects(text), "\(label): mark never touches the question area")
    check(near(Double(text.midX), Double(banner.midX), 0.5), "\(label): question is centered on the strip")
    check(mark.height <= banner.height - 16, "\(label): mark is smaller than the strip")
    for (i, c) in cards.enumerated() {
        let tab = Layout.tab(for: c)
        check(inner.intersection(c) == c || (c.minX >= Layout.margin - 0.5 && c.maxX <= size.width - Layout.margin + 0.5), "\(label): card \(i) on screen with margin", "\(c)")
        check(screen.contains(Layout.window(for: c)), "\(label): card \(i) window (with room to move) on screen")
        check(Layout.pad >= Motion.padNeeded(cardWidth: c.width), "\(label): card \(i) window has room for the rise and the 1.01 lift, so nothing is clipped", "pad \(Layout.pad) need \(Motion.padNeeded(cardWidth: c.width))")
        check(!tab.intersects(c), "\(label): number tab \(i) does not intersect its card content", "\(tab) \(c)")
        check(tab.maxY <= c.minY, "\(label): number tab \(i) is above the card")
        check(!banner.intersects(c) && !banner.intersects(tab), "\(label): question strip does not overlap card/tab \(i)")
        check(!none.intersects(c) && !none.intersects(tab), "\(label): None control does not overlap card/tab \(i)")
        for (j, d) in cards.enumerated() where j > i {
            check(!Layout.window(for: c).intersects(Layout.window(for: d)), "\(label): cards \(i) and \(j) (with tabs) do not overlap", "\(c) \(d)")
        }
    }
    check(Set(cards.map { $0.width }).count == 1 && Set(cards.map { $0.height }).count == 1, "\(label): all cards the same size")
    check(cards.allSatisfy { abs($0.height / $0.width - Layout.aspect) < 0.01 }, "\(label): every card keeps the one aspect ratio")
}
for n in 1...4 { checkLayout(display, n, label: "3440x1440 n=\(n)") }
for size in [CGSize(width: 1728, height: 1117), CGSize(width: 1440, height: 900), CGSize(width: 1920, height: 1080)] {
    for n in 1...4 { checkLayout(size, n, label: "\(Int(size.width))x\(Int(size.height)) n=\(n)") }
}
// the user's grid rules: 4 = 2 by 2, 3 = one row of three, 2 = side by side, 1 = centered
do {
    let c4 = Layout.cards(display: display, count: 4)
    check(c4[0].minY == c4[1].minY && c4[2].minY == c4[3].minY && c4[2].minY > c4[0].maxY, "grid: 4 options are two rows of two")
    check(c4[0].minX == c4[2].minX && c4[1].minX == c4[3].minX && c4[1].minX > c4[0].minX, "grid: 4 options are two columns (1,2 over 3,4)")
    for n in [2, 3] {
        let c = Layout.cards(display: display, count: n)
        check(c.allSatisfy { $0.minY == c[0].minY }, "grid: \(n) options are one row")
        check(zip(c, c.dropFirst()).allSatisfy { $0.maxX < $1.minX }, "grid: \(n) options go 1, 2, 3 left to right")
    }
    let c1 = Layout.cards(display: display, count: 1)[0]
    check(near(Double(c1.midX), 1720, 1), "grid: 1 option is centered", "\(c1)")
    for n in 1...4 {
        let c = Layout.cards(display: display, count: n)
        check(near(Double((c.map { $0.minX }.min()! + c.map { $0.maxX }.max()!) / 2), 1720, 1), "grid: \(n) options centered across")
    }
}
// "as large as fits": every card is the widest whole-point width the display allows (growing it 1 pt would not fit)
for size in [display, CGSize(width: 1728, height: 1117), CGSize(width: 1920, height: 1080)] {
    for n in 1...4 {
        let w = Layout.cards(display: size, count: n)[0].width
        let most = Layout.maxCardWidth(display: size, count: n)
        check(w <= most && w + 1 > most, "as large as fits: \(Int(size.width))x\(Int(size.height)) n=\(n) card is \(w), the limit is \(most)")
    }
}
// hover: what is under the mouse. The None button is hot ONLY while the mouse is over it.
do {
    let cards = Layout.cards(display: display, count: 4)
    let none = Layout.noneControl(display: display, cards: cards)
    let rest = Hover.state(at: CGPoint(x: 5, y: 5), cards: cards, none: none)
    check(rest == Hover.State(card: -1, none: false), "hover: mouse far from everything, None is NOT hot", "\(rest)")
    let gap = Hover.state(at: CGPoint(x: cards[0].maxX + 5, y: cards[0].midY), cards: cards, none: none)
    check(gap == Hover.State(card: -1, none: false), "hover: mouse in the gap between cards, None is NOT hot", "\(gap)")
    for (i, c) in cards.enumerated() {
        let h = Hover.state(at: CGPoint(x: c.midX, y: c.midY), cards: cards, none: none)
        check(h == Hover.State(card: i, none: false), "hover: mouse on card \(i) hovers that card and None is not hot", "\(h)")
    }
    let onNone = Hover.state(at: CGPoint(x: none.midX, y: none.midY), cards: cards, none: none)
    check(onNone == Hover.State(card: -1, none: true), "hover: mouse on None makes it hot", "\(onNone)")
    check(!cards.contains(where: { $0.intersects(none) }), "hover: None and the cards never overlap, so one point cannot be both")
}
check(Layout.cardIndex(at: CGPoint(x: 5, y: 5), cards: Layout.cards(display: display, count: 4)) == -1, "hit test: corner is no card")
// the question strip: right above the group, same width
do {
    let c = Layout.cards(display: display, count: 3)
    let b = Layout.banner(cards: c)
    check(b.width == c.last!.maxX - c[0].minX && b.height >= 64, "banner: spans the card row and is tall enough to read at arm's length", "\(b)")
}
check(Moment(pickId: "", project: "", question: "what x looks like", options: ["a"]).questionText == "what x looks like", "banner: question shown as written")
check(Moment(pickId: "", project: "", question: "Deciding: x", options: ["a"]).questionText == "x", "banner: a leading Deciding: is not said twice")

// ---------- motion (timing numbers; the animation itself is not exercised here) ----------
do {
    let m = Motion.entrance(cards: 4, reduceMotion: false)
    check(m.strip.delay == 0 && m.cards.map { $0.delay } == [0.04, 0.08, 0.12, 0.16], "motion: strip first, then cards staggered 40 ms")
    check(m.none.delay == 0.2 && m.none.rise == 0, "motion: None button follows the last card, fades without rising")
    check(m.cards.allSatisfy { $0.duration == 0.2 && $0.rise == 8 } && m.strip.duration == 0.2, "motion: each piece takes 200 ms and rises 8 pt")
    check(Motion.entranceTotal(cards: 4) == 0.4 && Motion.entranceTotal(cards: 1) == 0.28, "motion: entrance ends at 400 ms for 4 cards, 280 ms for 1")
    let r = Motion.entrance(cards: 3, reduceMotion: true)
    check(r.cards.allSatisfy { $0.rise == 0 } && r.strip.rise == 0, "motion: Reduce Motion means no rise, plain fades")
    check(Motion.hoverScale(reduceMotion: true) == 1 && Motion.hoverScale(reduceMotion: false) == 1.01, "motion: hover lift is 1.01, and none under Reduce Motion")
    check(Motion.hoverScale <= 1.01 && Motion.hoverDur == 0.12, "motion: hover is 120 ms and lifts at most 1.01")
    check(Motion.othersFade == 0.12 && Motion.pickHold == 0.18 && Motion.noneFade == 0.14, "motion: pick fades others 120 ms, holds the pick 180 ms; None fades 140 ms")
    check(abs(Motion.pickExitTotal - 0.3) < 0.0001, "motion: the process lives 300 ms after a pick, only to finish the fade")
}

// ---------- signals ----------
func box(_ x: Double, _ y: Double) -> [CGRect] { [CGRect(x: 0, y: 0, width: 100, height: 100), CGRect(x: 200, y: 0, width: 100, height: 100)] }
do {
    // mouse resting on card 0 when it appears, then moves around: only the movement counts
    let t = Tracker(cards: box(0, 0))
    t.sample(t: 0, x: 50, y: 50)
    t.sample(t: 100, x: 50, y: 50)               // still: no hover yet
    check(t.firstHover == -1 && t.visits == [0, 0], "signals: a resting mouse is not a hover")
    t.sample(t: 200, x: 60, y: 50)               // moves inside card 0: hover starts here
    t.sample(t: 700, x: 60, y: 50)               // rests 500 ms more over card 0
    t.sample(t: 800, x: 150, y: 50)              // leaves into the gap (dwell closes at this sample)
    t.sample(t: 900, x: 250, y: 50)              // enters card 1
    t.sample(t: 1400, x: 255, y: 50)
    t.sample(t: 1500, x: 50, y: 50)              // back to card 0
    t.finish(t: 1700, x: 55, y: 50)
    check(t.firstHover == 0, "signals: first hover is card 0")
    check(near(t.firstHoverMs, 200), "signals: first_hover_ms is 200", "\(t.firstHoverMs)")
    check(near(t.firstMoveMs ?? -1, 200), "signals: first_move_ms is 200", "\(String(describing: t.firstMoveMs))")
    check(t.visits == [2, 1], "signals: visits [2,1]", "\(t.visits)")
    check(t.hoverOrder == [0, 1, 0], "signals: hover order 0,1,0", "\(t.hoverOrder)")
    check(near(t.dwell[0], 600 + 200), "signals: dwell card 0 = 800", "\(t.dwell[0])")   // 200..800, then 1500..1700
    check(near(t.dwell[1], 600), "signals: dwell card 1 = 600", "\(t.dwell[1])")         // 900..1500
    check(t.path.first == [0, 50, 50], "signals: path starts at first sample")
}
do {
    // the user never moves before clicking: first_move_ms falls back to ms_to_pick, no hover
    let t = Tracker(cards: box(0, 0))
    t.sample(t: 0, x: 50, y: 50)
    t.finish(t: 900, x: 50, y: 50)
    check(t.firstHover == -1 && t.hoverOrder.isEmpty, "signals: no movement, no hover")
    check((t.signals(msToPick: 900)["first_move_ms"] as? Int) == 900, "signals: first_move_ms falls back to ms_to_pick")
}
do {
    // path cap: 100 seconds of constant 16 ms movement
    let t = Tracker(cards: box(0, 0))
    var ms = 0.0, x = 0.0
    while ms <= 100_000 { t.sample(t: ms, x: x, y: 500 + sin(ms / 300) * 40); ms += 16; x += 0.5 }
    t.finish(t: ms, x: x, y: 500)
    check(t.path.count <= 400, "path: capped at 400", "\(t.path.count)")
    check(t.path.count > 200, "path: still dense, not thrown away", "\(t.path.count)")
    let times = t.path.map { $0[0] }
    check(zip(times, times.dropFirst()).allSatisfy { $0 < $1 }, "path: time only goes forward")
    check(zip(times, times.dropFirst().dropLast()).allSatisfy { $1 - $0 >= 50 }, "path: at most one point per 50 ms (the final click point aside)")
    check((times.last ?? 0) >= 99_000, "path: keeps the END of the long path, not just the start", "\(times.last ?? 0)")
}
do {
    // short path: nothing is thinned, points are at least 50 ms apart
    let t = Tracker(cards: box(0, 0))
    for i in 0..<100 { t.sample(t: Double(i) * 16, x: Double(i), y: 10) }
    t.finish(t: 1700, x: 100, y: 10)
    let times = t.path.map { $0[0] }
    check(t.path.count > 20 && t.path.count < 40, "path: 1.6 s of movement gives about 1 point per 50 ms", "\(t.path.count)")
    check(zip(times, times.dropFirst().dropLast()).allSatisfy { $1 - $0 >= 50 }, "path: spacing at least 50 ms")
}

// ---------- JSON shape ----------
do {
    let m = try Moment.parse(Data(#"{"pick_id":"p1","project":"acmeco","question":"what the empty leads list looks like in AcmeCo","options":[{"html":"<b>a</b>"},"<i>b</i>"]}"#.utf8))
    check(m.options == ["<b>a</b>", "<i>b</i>"], "moment: accepts {html} objects and bare strings")
    let cards = Layout.cards(display: display, count: 2)
    let t = Tracker(cards: cards)
    t.sample(t: 0, x: 10, y: 10)
    t.sample(t: 100, x: cards[1].midX, y: cards[1].midY)
    t.finish(t: 400, x: cards[1].midX + 3, y: cards[1].midY)
    let obj = Output.build(moment: m, chosen: 1, msToPick: 400, shownAt: "2026-12-03T10:00:00.000Z", tracker: t, display: display)
    let line = Output.line(obj)
    check(!line.contains("\n"), "json: one line")
    let back = try JSONSerialization.jsonObject(with: Data(line.utf8)) as! [String: Any]
    for k in ["chosen", "none", "ms_to_pick", "hover_order", "shown_at", "signals", "display", "pick_id", "project"] {
        check(back[k] != nil, "json: has \(k)")
    }
    check((back["chosen"] as? Int) == 1 && (back["none"] as? Bool) == false, "json: chosen 1, none false")
    check((back["ms_to_pick"] as? Int) == 400, "json: ms_to_pick is an integer")
    let sig = back["signals"] as! [String: Any]
    for k in ["dwell_ms", "visits", "first_hover", "first_hover_ms", "first_move_ms", "path"] { check(sig[k] != nil, "json: signals.\(k)") }
    check((sig["dwell_ms"] as? [Int])?.count == 2 && (sig["visits"] as? [Int])?.count == 2, "json: per-option arrays have one entry per shown option")
    let path = sig["path"] as! [[Int]]
    check(path.allSatisfy { $0.count == 3 }, "json: path points are [t_ms, x, y]")
    let disp = back["display"] as! [String: Any]
    check((disp["w"] as? Int) == 3440 && (disp["h"] as? Int) == 1440, "json: display w/h")
    check((disp["cards"] as? [[Int]])?.count == 2 && (disp["cards"] as! [[Int]]).allSatisfy { $0.count == 4 }, "json: display.cards are [x,y,w,h]")
    // none: chosen is null
    let none = try JSONSerialization.jsonObject(with: Data(Output.line(Output.build(moment: m, chosen: nil, msToPick: 50, shownAt: "x", tracker: t, display: display)).utf8)) as! [String: Any]
    check(none["chosen"] is NSNull && (none["none"] as? Bool) == true, "json: none gives chosen null, none true")
    let to = try JSONSerialization.jsonObject(with: Data(Output.line(Output.build(moment: m, chosen: nil, msToPick: 50, shownAt: "x", tracker: t, display: display, timedOut: true)).utf8)) as! [String: Any]
    check((to["timed_out"] as? Bool) == true && (to["none"] as? Bool) == true, "json: a timeout answers as none and says timed_out")
    check(back["timed_out"] == nil, "json: timed_out is absent on a normal pick")
    check((try? Moment.parse(Data(#"{"question":"q","options":[]}"#.utf8))) == nil, "moment: 0 options refused")
    check((try? Moment.parse(Data(#"{"options":["a"]}"#.utf8))) == nil, "moment: missing question refused")
    check((try? Moment.parse(Data(#"{"question":"  ","options":["a"]}"#.utf8))) == nil, "moment: blank question refused")
    check(m.question == "what the empty leads list looks like in AcmeCo", "moment: question kept")
    check((try? Moment.parse(Data(#"{"question":"q","options":["a","b","c","d","e"]}"#.utf8))) == nil, "moment: 5 options refused")
} catch { check(false, "json: threw \(error)") }

// ---------- the note line (--note) ----------
do {
    let m = try Moment.parse(Data(#"{"question":"q","options":["a","b"]}"#.utf8))
    let t = Tracker(cards: Layout.cards(display: display, count: 2))
    t.sample(t: 0, x: 10, y: 10); t.finish(t: 400, x: 10, y: 10)
    func out(_ note: String?, chosen: Int? = 1) throws -> [String: Any] {
        let o = Output.build(moment: m, chosen: chosen, msToPick: 400, shownAt: "x", tracker: t, display: display, note: note, msToNote: 2300.4)
        let line = Output.line(o)
        check(!line.contains("\n"), "note: the JSON stays one line")
        return try JSONSerialization.jsonObject(with: Data(line.utf8)) as! [String: Any]
    }
    for (empty, name) in [(String?.none, "no note"), ("", "empty line"), ("   \t\n ", "only spaces")] {
        let o = try out(empty)
        check(o["note"] == nil && o["ms_to_note"] == nil, "note: \(name) leaves note and ms_to_note out of the JSON", "\(o["note"] ?? "")")
        check((o["chosen"] as? Int) == 1 && (o["ms_to_pick"] as? Int) == 400, "note: \(name) still sends the pick")
    }
    let o = try out("  tighter spacing \n")
    check((o["note"] as? String) == "tighter spacing", "note: present and trimmed when typed", "\(o["note"] ?? "nil")")
    check((o["ms_to_note"] as? Int) == 2300 && (o["ms_to_pick"] as? Int) == 400, "note: ms_to_note is added, ms_to_pick stays the card choice")
    check((try out("a\nb\tc"))["note"] as? String == "a\nb c", "note: line breaks are kept, tabs become spaces")
    check(Note.clean("a\r\nb\u{2028}c") == "a\nb\nc", "note: every kind of line break is one plain line break")
    check((try out("words", chosen: nil))["note"] == nil, "note: None of these never carries a note")
    // --timeout with the line open and words half typed: they were never sent
    for chosen in [Int?.none, 1] {
        let line = Output.line(Output.build(moment: m, chosen: chosen, msToPick: 400, shownAt: "x", tracker: t, display: display,
                                            timedOut: true, note: "make it less", msToNote: 900))
        let late = try JSONSerialization.jsonObject(with: Data(line.utf8)) as! [String: Any]
        check((late["timed_out"] as? Bool) == true, "timeout: the JSON says timed_out")
        check(late["note"] == nil && late["ms_to_note"] == nil, "timeout: unsent words never go out as a note", line)
    }
    let long = String(repeating: "x", count: 2000)
    check((try out(long))["note"] as? String == long, "note: a 2,000 character note comes back whole")
    check((try out(long + "y"))["note"] as? String == long, "note: 2,001 characters are cut to 2,000")
    check(((try out(String(repeating: "x", count: 5000)))["note"] as? String)?.count == 2000, "note: a very long paste is cut to 2,000")
    check(Note.clean("   " + String(repeating: "y", count: 2000))?.count == 2000, "note: spaces in front are trimmed before the cut")
    check(Note.clean(String(repeating: "z", count: 1999) + " tail")?.count == 1999, "note: no trailing space left by the cut")
    let family = "\u{1F468}\u{200D}\u{1F469}\u{200D}\u{1F467}"        // one emoji, 5 code points
    let cut = Note.clean(String(repeating: family, count: 600))!
    check(cut.unicodeScalars.count == 2000 && cut == String(repeating: family, count: 400), "note: an emoji is never cut in half", "\(cut.unicodeScalars.count)")
    check(Note.clean(String(repeating: "x", count: 1998) + family)?.count == 1998, "note: an emoji that would pass 2,000 is left out whole")
} catch { check(false, "note: threw \(error)") }
do {
    check(Note.key(command: "insertNewline:", shift: false) == .send, "field keys: Return sends")
    check(Note.key(command: "insertNewline:", shift: true) == .lineBreak, "field keys: Shift+Return is a line break")
    check(Note.key(command: "insertNewlineIgnoringFieldEditor:", shift: false) == .lineBreak, "field keys: Option+Return is a line break")
    check(Note.key(command: "cancelOperation:", shift: false) == .cancel, "field keys: Esc goes back")
    check(Note.key(command: "insertTab:", shift: false) == .swallow && Note.key(command: "insertBacktab:", shift: true) == .swallow, "field keys: Tab does nothing")
    check(Note.key(command: "moveLeft:", shift: false) == .pass, "field keys: everything else is ordinary typing")
    check([1, 2, 4, 9].map { Layout.noteHeight(lines: $0, width: 849) } == [48, 68, 108, 108], "field height, wide card: 1, 2, 4 and 9 lines give 48, 68, 108, 108")
    check([1, 2, 4, 9].map { Layout.noteHeight(lines: $0, width: 486) } == [74, 94, 134, 134], "field height, narrow card: one more row for the label and keys")
    check(Layout.noteOneRow(width: 714) && !Layout.noteOneRow(width: 713), "field: one row from 714 pt wide")
    check(Layout.noteHeight(lines: 0, width: 849) == 48 && Note.maxLines == 4, "field height: never less than one line, grows to four")
    check(Motion.noteEntrance(reduceMotion: false) == Motion.Step(delay: 0, duration: 0.12, rise: 6), "motion: the field fades in over 120 ms and rises 6 pt")
    check(Motion.noteEntrance(reduceMotion: true).rise == 0, "motion: Reduce Motion means the field only fades")
    check([Note.label, Note.button, Note.hint, Note.alwaysText].allSatisfy { !$0.contains("\u{2014}") }, "note: no em dashes in anything the user reads")
}
do {
    func k(_ mode: Bool, _ open: Bool, _ hovered: Int, _ moved: Bool, _ done: Bool = false) -> [Bool] {
        let r = Note.keys(noteMode: mode, noteOpen: open, hovered: hovered, mouseMoved: moved, finished: done)
        return [r.esc, r.tab]
    }
    check(k(false, false, 1, true) == [true, false], "keys: without --note only Esc is ever held")
    check(k(true, false, -1, true) == [true, false], "keys: Tab is not held with no card hovered")
    check(k(true, false, 0, true) == [true, true], "keys: Tab is held while a card is hovered")
    check(k(true, false, 0, false) == [true, false], "keys: a card under a mouse that never moved does not take Tab")
    check(k(true, true, 0, true) == [false, false], "keys: note line open, nothing is held (typing goes to the line)")
    check(k(true, false, 0, true, true) == [false, false] && k(true, true, 0, true, true) == [false, false], "keys: after the answer nothing is held")
}
do {
    // time spent in the note line is not hover time
    let t = Tracker(cards: box(0, 0))
    t.sample(t: 0, x: 40, y: 50); t.sample(t: 100, x: 50, y: 50)
    t.finish(t: 300, x: 50, y: 50)               // note line opens
    t.resume(t: 5300)                            // closed again 5 s later
    t.finish(t: 5400, x: 50, y: 50)
    check(near(t.dwell[0], 300), "note: dwell skips the time in the note line", "\(t.dwell[0])")
}
// what happens to an open line
do {
    var f = NoteFlow()
    check(f.click(1) == .pick && f.click(nil) == .pick, "flow: with no line open every click is a plain pick")
    check(f.open(1) == "" && f.card == 1, "flow: opening chooses the card, empty line")
    check(f.click(1) == .ignore, "flow: double click on Add a note: the second click on the chosen card does not send")
    check(f.click(1) == .ignore && f.card == 1, "flow: more clicks on it still do nothing, the line stays open")
    check(f.click(0) == .pick, "flow: a click on another card is a plain pick")

    f.lostKeyboard(typed: "half a thou")
    check(f.card == nil, "flow: clicking into another app closes the line")
    let k = Note.keys(noteMode: true, noteOpen: f.card != nil, hovered: -1, mouseMoved: true, finished: false)
    check(k.esc && !k.tab, "flow: after that Esc is held again, so None works")
    check(f.click(1) == .pick, "flow: after that the same card is a plain pick again")
    check(f.open(2) == "", "flow: kept words do not move to another card")
    f.escape()
    check(f.open(1) == "half a thou", "flow: reopening the card puts the words back")
    f.escape()
    check(f.card == nil && f.open(1) == "", "flow: Esc drops the words")
}

// how often the line was opened and backed out of
do {
    var f = NoteFlow()
    check(f.opens == 0 && f.cancels == 0, "note counts: nothing before the line is used")
    f.escape()
    check(f.cancels == 0, "note counts: Esc with no line open is not a cancel")
    _ = f.open(1); f.escape(); _ = f.open(1)
    check(f.opens == 2 && f.cancels == 1, "note counts: opened, backed out, opened again", "\(f.opens) \(f.cancels)")
    f.lostKeyboard(typed: "x")
    check(f.opens == 2 && f.cancels == 1, "note counts: clicking into another app is not a cancel")
    _ = f.open(0)
    _ = f.click(1)
    check(f.opens == 3 && f.cancels == 1, "note counts: picking another card is not a cancel")

    let m = try Moment.parse(Data(#"{"question":"q","options":["a","b"]}"#.utf8))
    let t = Tracker(cards: Layout.cards(display: display, count: 2))
    t.sample(t: 0, x: 10, y: 10); t.finish(t: 400, x: 10, y: 10)
    func line(_ opens: Int, _ cancels: Int, chosen: Int? = 1, note: String? = nil) -> String {
        Output.line(Output.build(moment: m, chosen: chosen, msToPick: 400, shownAt: "x", tracker: t, display: display,
                                 note: note, msToNote: 900, noteOpens: opens, noteCancels: cancels))
    }
    func obj(_ s: String) throws -> [String: Any] { try JSONSerialization.jsonObject(with: Data(s.utf8)) as! [String: Any] }
    let plain = Output.line(Output.build(moment: m, chosen: 1, msToPick: 400, shownAt: "x", tracker: t, display: display))
    check(line(0, 0) == plain && !plain.contains("note_"), "note counts: both zero leaves the JSON byte for byte as before", line(0, 0))
    let sent = try obj(line(2, 1, note: "add task"))
    check((sent["note_opens"] as? Int) == 2 && (sent["note_cancels"] as? Int) == 1 && (sent["ms_to_note"] as? Int) == 900,
          "note counts: sent with the note")
    for chosen in [Int?.none, 0] {
        let o = try obj(line(1, 1, chosen: chosen))
        check((o["note_opens"] as? Int) == 1 && (o["note_cancels"] as? Int) == 1 && o["note"] == nil,
              "note counts: kept when no note was sent (None or a plain pick)")
    }
    let once = try obj(line(1, 0, note: "x"))
    check((once["note_opens"] as? Int) == 1 && (once["note_cancels"] as? Int) == 0, "note counts: a zero beside a non-zero is sent")
} catch { check(false, "note counts: threw \(error)") }

for size in [display, CGSize(width: 1512, height: 982), CGSize(width: 1728, height: 1117), CGSize(width: 1440, height: 900), CGSize(width: 1920, height: 1080)] {
    let screen = CGRect(origin: .zero, size: size)
    for n in 1...4 {
        let cards = Layout.cards(display: size, count: n)
        let none = Layout.noneControl(display: size, cards: cards)
        let banner = Layout.banner(cards: cards)
        let hint = Layout.alwaysHint(display: size, cards: cards)
        let group = "note layout \(Int(size.width))x\(Int(size.height)) n=\(n)"
        check(screen.contains(hint), "\(group): the hint is on screen", "\(hint)")
        check(!hint.intersects(none) && !hint.intersects(banner), "\(group): the hint clears None and the strip", "\(hint) \(none)")
        check(hint.minY >= none.minY && hint.maxY <= none.maxY && hint.minX > none.maxX, "\(group): the hint is in None's row, to one side")
        check(cards.allSatisfy { !hint.intersects($0) && !hint.intersects(Layout.tab(for: $0)) }, "\(group): the hint clears every card and tab")
        check(hint.height < none.height && (hint.maxX <= cards.map { $0.maxX }.max()! || hint.minX == none.maxX + Layout.alwaysHintMinGap),
              "\(group): the hint is lower than None and stays within the cards unless there is no room")
        if size.width == 3440 || size.width == 1512 { check(hint.maxX <= cards.map { $0.maxX }.max()!, "\(group): the hint ends within the cards") }
        check(hint.minX - none.maxX <= Layout.alwaysHintGap, "\(group): the hint stays close to None", "\(hint.minX - none.maxX)")
        for (i, c) in cards.enumerated() {
            let label = "\(group) card \(i)"
            let pill = Layout.addNotePill(for: c)
            check(c.contains(pill) && abs(pill.midX - c.midX) <= 0.5, "\(label): the pill is on its card, bottom centre", "\(pill)")
            check(pill.height >= 32 && pill.maxY == c.maxY - Layout.addNoteInset, "\(label): the pill is at least 32 pt tall")
            check(!pill.intersects(none) && !pill.intersects(hint) && !pill.intersects(banner), "\(label): the pill clears None, the hint and the strip")
            for (j, d) in cards.enumerated() {
                check(!pill.intersects(Layout.tab(for: d)) && (j == i || !pill.intersects(d)), "\(label): the pill clears card \(j) and its tab")
            }
            for lines in [1, 2, 4, 9] {
                let f = Layout.noteLine(for: c, lines: lines)
                check(screen.contains(f) && c.contains(f), "\(label): \(lines) lines: the field is fully inside its own card", "\(f) \(c)")
                for (j, d) in cards.enumerated() where j != i {
                    check(!f.intersects(d) && !f.intersects(Layout.tab(for: d)), "\(label): \(lines) lines: the field clears card \(j) and its tab", "\(f) \(d)")
                }
                check(!f.intersects(none) && !f.intersects(hint) && !f.intersects(banner) && !f.intersects(Layout.tab(for: c)),
                      "\(label): \(lines) lines: the field clears None, the hint, the strip and its own tab", "\(f)")
                check(f.minX - c.minX == 12 && c.maxX - f.maxX == 12 && c.maxY - f.maxY == 12, "\(label): \(lines) lines: 12 pt in from left, right and bottom")
                check(f.height == Layout.noteHeight(lines: lines, width: f.width), "\(label): \(lines) lines: grows upward by the line")
                check(f.contains(pill), "\(label): \(lines) lines: the field takes the pill's place", "\(f) \(pill)")
                let t = Layout.noteText(in: f)
                check(f.contains(t) && t.width >= 360, "\(label): room to type", "\(t.width)")
                check(t.minX - f.minX >= 14 && t.minY - f.minY >= 14 && f.maxY - t.maxY >= 14, "\(label): 14 pt or more of padding")
                check(t.height == CGFloat(min(lines, 4)) * Layout.noteLineHeight, "\(label): the text area holds exactly the shown lines")
                if !Layout.noteOneRow(width: f.width) {
                    check(f.width >= 2 * Layout.notePadX + Layout.noteLabelWidth + Layout.noteTrailingWidth + Layout.noteTrailingGap
                          && t.minY >= f.minY + Layout.notePadY + Layout.noteHeaderHeight, "\(label): label and keys fit side by side above the words", "\(f.width)")
                }
            }
        }
    }
}

// ---------- a refine round: "This is it", a relabelled None, the earlier picks (lane 11) ----------
do {
    let m = try Moment.parse(Data(#"{"question":"Round 2","options":["a","b","c"],"done_label":"This is it","none_label":"","history":["1 Add: a due-date banner","2 This is it"]}"#.utf8))
    check(m.doneLabel == "This is it" && m.noneLabel == nil && m.history == ["1 Add: a due-date banner", "2 This is it"],
          "moment: done_label and history are read; a blank none_label is ignored")
    let plain = try Moment.parse(Data(#"{"question":"q","options":["a","b"]}"#.utf8))
    check(plain.doneLabel == nil && plain.history.isEmpty, "moment: an ordinary fork has no done button and no history")
    for size in [display, CGSize(width: 1440, height: 900), CGSize(width: 1728, height: 1117), CGSize(width: 1920, height: 1080)] {
        for n in 1...4 {
            let label = "\(Int(size.width))x\(Int(size.height)) n=\(n)"
            let cards = Layout.cards(display: size, count: n)
            let none = Layout.noneControl(display: size, cards: cards)
            let done = Layout.doneControl(display: size, cards: cards)
            let screen = CGRect(origin: .zero, size: size)
            check(screen.contains(done), "\(label): This is it is on screen", "\(done)")
            check(!done.intersects(none) && done.maxX + Layout.doneGap <= none.minX + 0.5 && done.minY == none.minY,
                  "\(label): This is it sits left of None on its row, never touching it")
            check(cards.allSatisfy { !$0.intersects(done) && !Layout.tab(for: $0).intersects(done) }, "\(label): This is it never covers a card")
            check(!done.intersects(Layout.alwaysHint(display: size, cards: cards)), "\(label): This is it never touches the note hint")
            for withDone in [true, false] {
                let h = Layout.historyStrip(display: size, cards: cards, done: withDone)
                if h == .zero { continue }
                check(screen.contains(h) && h.width >= Layout.historyMinWidth, "\(label): history strip on screen and wide enough")
                check(!h.intersects(none) && !(withDone && h.intersects(done)), "\(label): history strip never touches the buttons", "\(h)")
                check(cards.allSatisfy { !$0.intersects(h) }, "\(label): history strip never covers a card")
                check(!h.intersects(Layout.alwaysHint(display: size, cards: cards)), "\(label): history strip never touches the note hint")
            }
        }
    }
    let cards = Layout.cards(display: display, count: 3)
    let none = Layout.noneControl(display: display, cards: cards), done = Layout.doneControl(display: display, cards: cards)
    check(Hover.state(at: CGPoint(x: done.midX, y: done.midY), cards: cards, none: none, done: done) == Hover.State(card: -1, none: false, done: true),
          "hover: the mouse on This is it makes it hot, not None")
    check(Hover.state(at: CGPoint(x: done.midX, y: done.midY), cards: cards, none: none) == Hover.State(card: -1, none: false),
          "hover: without a done button that spot is empty")
    let t = Tracker(cards: cards)
    t.finish(t: 300, x: done.midX, y: done.midY)
    let o = try JSONSerialization.jsonObject(with: Data(Output.line(Output.build(moment: m, chosen: nil, msToPick: 300, shownAt: "x", tracker: t,
                                                                                 display: display, done: true)).utf8)) as! [String: Any]
    check((o["done"] as? Bool) == true && (o["none"] as? Bool) == false && o["chosen"] is NSNull, "json: This is it gives done true, none false, chosen null")
    let n2 = try JSONSerialization.jsonObject(with: Data(Output.line(Output.build(moment: m, chosen: nil, msToPick: 300, shownAt: "x", tracker: t,
                                                                                  display: display)).utf8)) as! [String: Any]
    check(n2["done"] == nil && (n2["none"] as? Bool) == true, "json: None of these never says done")
    let to = try JSONSerialization.jsonObject(with: Data(Output.line(Output.build(moment: m, chosen: nil, msToPick: 300, shownAt: "x", tracker: t,
                                                                                  display: display, timedOut: true, done: true)).utf8)) as! [String: Any]
    check(to["done"] == nil, "json: a timeout is never This is it")
} catch { check(false, "refine: threw \(error)") }

// ---------- the one queue (lane 12): the project, "N more waiting", the next projects, and "Decide later" ----------
do {
    let m = try Moment.parse(Data(#"{"project":"shop","question":"q","options":["a","b"],"queue":{"waiting":2,"next":["blog","docs"]},"later":true}"#.utf8))
    check(m.waiting == 2 && m.nextProjects == ["blog", "docs"] && m.canLater, "moment: the queue line and the Decide later button are read")
    check(m.decidingLabel == "DECIDING \u{00B7} SHOP", "strip: the project this picker is for is named", m.decidingLabel)
    check(m.waitingText?.count == "2 MORE WAITING" && m.waitingText?.next == "Next: blog, docs", "strip: 2 more waiting, next blog then docs")
    let alone = try Moment.parse(Data(#"{"question":"q","options":["a","b"]}"#.utf8))
    check(alone.waiting == 0 && alone.waitingText == nil && !alone.canLater && alone.decidingLabel == "DECIDING",
          "moment: an ask with nobody behind it says nothing about a queue; no project = plain DECIDING")
    let bad = try Moment.parse(Data(#"{"question":"q","options":["a"],"queue":{"waiting":-3,"next":[1,"x"]}}"#.utf8))
    check(bad.waiting == 0 && bad.nextProjects == ["x"], "moment: a bad queue count is never shown")
    for size in [display, CGSize(width: 1440, height: 900), CGSize(width: 1728, height: 1117), CGSize(width: 1920, height: 1080)] {
        for n in 1...4 {
            let label = "\(Int(size.width))x\(Int(size.height)) n=\(n)"
            let cards = Layout.cards(display: size, count: n)
            let none = Layout.noneControl(display: size, cards: cards), done = Layout.doneControl(display: size, cards: cards)
            let later = Layout.laterControl(display: size, cards: cards)
            let laterR = Layout.laterControl(display: size, cards: cards, done: true)      // a refine round: left of This is it
            let hint = Layout.alwaysHint(display: size, cards: cards)
            let hintR = Layout.alwaysHint(display: size, cards: cards, later: laterR)
            let banner = Layout.banner(cards: cards), q = Layout.queueText(in: banner)
            let screen = CGRect(origin: .zero, size: size)
            check(screen.contains(later) && screen.contains(laterR), "\(label): Decide later is on screen", "\(later)")
            check(later.maxX + Layout.doneGap <= none.minX + 0.5 && later.minY == none.minY, "\(label): Decide later sits left of None on its row")
            check((laterR.maxX + Layout.doneGap <= done.minX + 0.5 || laterR.minX >= none.maxX + Layout.doneGap - 0.5) && laterR.minY == none.minY
                  && !laterR.intersects(none) && !laterR.intersects(done), "\(label): in a refine round it sits left of This is it, or right of None")
            check(!later.intersects(hint) && !laterR.intersects(hintR) && screen.contains(hint) && hintR.maxX <= size.width - Layout.margin / 2,
                  "\(label): the note hint never touches Decide later and stays on screen", "\(hintR)")
            check(cards.allSatisfy { !$0.intersects(later) && !$0.intersects(laterR) && !Layout.tab(for: $0).intersects(later) },
                  "\(label): Decide later never covers a card")
            for withDone in [true, false] {
                let h = Layout.historyStrip(display: size, cards: cards, done: withDone, later: true)
                // lane 11's EARLIER strip: wherever it showed before Decide later existed, it still shows
                if withDone && Layout.historyStrip(display: size, cards: cards, done: true) != .zero {
                    check(h != .zero && screen.contains(h) && h.width >= Layout.historyMinWidth, "\(label): a refine round with Decide later still shows EARLIER", "\(h)")
                }
                if h == .zero { continue }
                check(!(withDone ? [none, done, laterR, hintR] : [none, later, hint]).contains { $0.intersects(h) }, "\(label): history strip never touches a button or the hint", "\(h)")
                check(cards.allSatisfy { !$0.intersects(h) && !Layout.tab(for: $0).intersects(h) }, "\(label): history strip never covers a card")
                check(h.maxY <= size.height - Layout.margin / 2, "\(label): history strip keeps clear of the bottom edge")
            }
            check(banner.contains(q) && !q.intersects(Layout.bannerText(in: banner)) && !q.intersects(Layout.brandMark(in: banner)),
                  "\(label): the queue line sits inside the strip, clear of the question and the mark", "\(q)")
        }
    }
    let cards = Layout.cards(display: display, count: 2)
    let none = Layout.noneControl(display: display, cards: cards), later = Layout.laterControl(display: display, cards: cards)
    check(Hover.state(at: CGPoint(x: later.midX, y: later.midY), cards: cards, none: none, later: later) == Hover.State(card: -1, none: false, later: true),
          "hover: the mouse on Decide later makes it hot, not None")
    let t = Tracker(cards: cards)
    t.finish(t: 300, x: later.midX, y: later.midY)
    let o = try JSONSerialization.jsonObject(with: Data(Output.line(Output.build(moment: m, chosen: nil, msToPick: 300, shownAt: "x", tracker: t,
                                                                                 display: display, later: true)).utf8)) as! [String: Any]
    check((o["later"] as? Bool) == true && (o["none"] as? Bool) == false && o["chosen"] is NSNull, "json: Decide later gives later true, none false")
    let to = try JSONSerialization.jsonObject(with: Data(Output.line(Output.build(moment: m, chosen: nil, msToPick: 300, shownAt: "x", tracker: t,
                                                                                  display: display, timedOut: true, later: true)).utf8)) as! [String: Any]
    check(to["later"] == nil, "json: a timeout is never Decide later")
} catch { check(false, "queue: threw \(error)") }

// ---------- presence (lane 12 review): mouse, keys and an open note all keep the picker "touched" ----------
do {
    var p = Presence()
    let still = CGPoint(x: 100, y: 100)
    check(!p.step(now: 0, mouse: still, noteOpen: false), "presence: the first look is not a touch")
    check(!p.step(now: 5, mouse: still, noteOpen: false), "presence: a mouse that never moves, no keys, no note = no touch")
    check(p.step(now: 6, mouse: CGPoint(x: 101, y: 100), noteOpen: false), "presence: the mouse moved = touch")
    check(!p.step(now: 6.2, mouse: CGPoint(x: 140, y: 100), noteOpen: false), "presence: at most one touch a second")
    p.key()
    check(p.step(now: 7.5, mouse: CGPoint(x: 140, y: 100), noteOpen: false), "presence: a key press with the mouse still = touch")
    check(!p.step(now: 9, mouse: CGPoint(x: 140, y: 100), noteOpen: false), "presence: the key counted once")
    // a person typing a note for 200 seconds without touching the mouse: touched every second, never away
    var touches = 0, longestGap = 0.0, last = 9.0
    for i in 0..<800 {
        let t = 10 + Double(i) * 0.25
        if i % 12 == 0 { p.key() }                                   // a key every 3 s
        if p.step(now: t, mouse: CGPoint(x: 140, y: 100), noteOpen: true) { touches += 1; longestGap = max(longestGap, t - last); last = t }
    }
    check(touches >= 190 && longestGap <= 1.01, "presence: typing a note keeps the picker touched every second", "touches=\(touches) gap=\(longestGap)")
    var q = Presence()
    _ = q.step(now: 0, mouse: still, noteOpen: true)
    var gap = 0.0, lt = 0.0
    for i in 1...400 { let t = Double(i) * 0.25; if q.step(now: t, mouse: still, noteOpen: true) { gap = max(gap, t - lt); lt = t } }
    check(gap <= 1.01 && lt >= 99, "presence: an open note field alone counts as being there (no keys yet, thinking)", "gap=\(gap)")
}

// ---------- lane 14: the card windows (Card.swift) ----------
do {
    func spec(_ size: String, _ n: Int, keys: [String: Any], kind: String = "ship", details: [String: Any] = [:]) -> CardSpec? {
        let choices = (0..<n).map { ["label": "c\($0)"] }
        return try? CardSpec.parse(["card": ["kind": kind, "size": size, "width": Card.defaultWidth[size]!, "html": "<html></html>",
                                             "choices": choices, "keys": keys, "details": details] as [String: Any]])!
    }
    check((try? CardSpec.parse(["question": "q"])) ?? nil == nil, "card: a plain picker moment has no card")
    check((try? CardSpec.parse(["card": ["size": "huge", "html": "x", "choices": [1, 2]]])) == nil, "card: an unknown size is refused")
    // where the window sits: his screen (3440 x 1440, menu bar 40) and a laptop (1440 x 900)
    for (label, vis) in [("3440x1440", CGRect(x: 0, y: 40, width: 3440, height: 1400)), ("1440x900", CGRect(x: 0, y: 40, width: 1440, height: 860))] {
        for (size, h) in [("small", 300.0), ("medium", 760.0), ("large", 980.0)] {
            let f = Card.frame(visible: vis, width: CGFloat(Card.defaultWidth[size]!), height: CGFloat(h))
            let c = Card.cardRect(window: f)
            check(vis.insetBy(dx: Card.edge - 0.5, dy: Card.edge - 0.5).contains(c), "card \(label) \(size): the card is on screen, edge kept", "\(c)")
            check(abs(c.maxX - (vis.maxX - Card.edge)) < 0.5 && abs(c.minY - (vis.minY + Card.edge)) < 0.5, "card \(label) \(size): docked top right", "\(c)")
            check(c.width <= CGFloat(Card.defaultWidth[size]!), "card \(label) \(size): never wider than its size", "\(c.width)")
        }
    }
    let small = Card.cardRect(window: Card.frame(visible: CGRect(x: 0, y: 40, width: 3440, height: 1400), width: 476, height: 300))
    check(small.width == 476, "card: small is the 476 pt mini player on his screen")
    // keys: screen order, Enter on the action (the right). Which app a key reaches is the window's business (CardWindow.swift): only its own
    check(spec("small", 2, keys: ["1": 0, "2": 1, "return": 1])!.keys == ["1": 0, "2": 1, "return": 1], "card keys: 1 = left, 2 = right, return = the action on the right")
    check(spec("small", 2, keys: ["1": 0, "2": 5, "x": 1])!.keys == ["1": 0], "card keys: a key to no choice, or an unknown key, is dropped")
    // navigation: the first load only
    var nav = CardNavigation()
    let page = "file:///ghost-card/card.html"
    check(!nav.allows(mainFrame: true, other: false, url: page), "card navigation: a link is never followed, even before the page loaded")
    check(nav.allows(mainFrame: true, other: true, url: page), "card navigation: the program's own first load")
    check(nav.allows(mainFrame: false, other: true, url: "about:srcdoc"), "card navigation: a taste build's frame")
    check(!nav.allows(mainFrame: false, other: true, url: "https://example.com"), "card navigation: a frame goes nowhere else")
    check(!nav.allows(mainFrame: false, other: false, url: "about:blank"), "card navigation: a link in a frame is not followed")
    check(!nav.allows(mainFrame: true, other: true, url: "https://example.com"), "card navigation: a script cannot move the page")
    check(!nav.allows(mainFrame: true, other: true, url: page), "card navigation: not even to load itself again")
    // the JSON line
    let d = CGSize(width: 3440, height: 1440), r = CGRect(x: 2944, y: 60, width: 476, height: 300)
    let sig: [String: Any] = ["dwell_ms": [120, 900], "visits": [1, 2], "first_hover": 1, "first_hover_ms": 300, "first_move_ms": 100, "path": [[0, 1, 2]]]
    let ok = Card.output(pickId: "f1", project: "shop", answer: ["chosen": 1, "key": "return", "ms_to_pick": 2100, "hover_order": [0, 1, 7], "signals": sig],
                         shownAt: "t", display: d, card: r, timedOut: false, msOpen: 9999, count: 2)
    check(ok["chosen"] as? Int == 1 && ok["none"] as? Bool == false && ok["key"] as? String == "return", "card output: Enter answered the action")
    check(ok["ms_to_pick"] as? Int == 2100 && (ok["hover_order"] as? [Int]) == [0, 1], "card output: time kept, a hover on no choice dropped")
    check(((ok["signals"] as? [String: Any])?["dwell_ms"] as? [Int]) == [120, 900], "card output: the signals are passed through like a pick's")
    check(((ok["display"] as? [String: Any])?["cards"] as? [[Int]]) == [[2944, 60, 476, 300]], "card output: the card's place on screen")
    let later = Card.output(pickId: "f1", project: "shop", answer: ["chosen": NSNull(), "later": true, "key": "space"], shownAt: "t", display: d, card: r,
                            timedOut: false, msOpen: 10, count: 2)
    check(later["later"] as? Bool == true && later["none"] as? Bool == false && later["chosen"] is NSNull, "card output: Later is not an answer")
    let gone = Card.output(pickId: "f1", project: "shop", answer: ["chosen": 1, "key": "2"], shownAt: "t", display: d, card: r, timedOut: true, msOpen: 10, count: 2)
    check(gone["timed_out"] as? Bool == true && gone["chosen"] is NSNull && gone["key"] == nil, "card output: a timeout carries no pick and no key")
    let bad = Card.output(pickId: "f1", project: "shop", answer: ["chosen": 9], shownAt: "t", display: d, card: r, timedOut: false, msOpen: 10, count: 2)
    check(bad["chosen"] is NSNull, "card output: a choice that was not shown is never sent")
    // lane 18: Done and the note line on the big window and the loop-back card
    let fin = Card.output(pickId: "f1", project: "shop", answer: ["chosen": NSNull(), "done": true, "note": "  bigger title  "], shownAt: "t", display: d, card: r, timedOut: false, msOpen: 10, count: 2)
    check(fin["done"] as? Bool == true && fin["note"] as? String == "bigger title", "card output: Done and a trimmed note are passed on")
    // lane 16b: the pinned notes of a run review travel with the answer; a list that cannot be written is never silently dropped
    func noted(_ a: [String: Any], timedOut: Bool = false) -> Any? {
        Card.output(pickId: "f1", project: "shop", answer: a, shownAt: "t", display: d, card: r, timedOut: timedOut, msOpen: 10, count: 2)["notes"]
    }
    let note: [String: Any] = ["step": 2, "x": 0.25, "y": 0.75, "text": "too low"]
    check((noted(["chosen": 1, "notes": [note]]) as? [[String: Any]])?.first?["text"] as? String == "too low", "card output: the notes are passed on")
    check(noted(["chosen": 1]) == nil && noted(["chosen": 1, "notes": [Any]()]) == nil, "card output: no notes, no notes field")
    check(noted(["chosen": 1, "notes": [note]], timedOut: true) == nil && noted(["chosen": NSNull(), "later": true, "notes": [note]]) == nil,
          "card output: a timeout or Later carries no notes")
    check(noted(["chosen": 1, "notes": [["x": Double.nan]]]) as? String == "unreadable", "card output: unreadable notes are not an approval")
    // unsent notes are written to the draft file as they are typed
    let draft = FileManager.default.temporaryDirectory.appendingPathComponent("ghost-draft-\(UUID().uuidString).json").path
    func saved() -> [[String: Any]]? {
        ((try? JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: draft)))) as? [String: Any])?["notes"] as? [[String: Any]]
    }
    Card.saveDraft(["notes": [note]], to: draft)
    check(saved()?.first?["text"] as? String == "too low", "card draft: the note is on disk")
    Card.saveDraft(["notes": [["x": Double.nan]]], to: draft)
    Card.saveDraft(["other": 1], to: draft)
    check(saved()?.count == 1, "card draft: a message that cannot be written leaves the last good notes")
    Card.saveDraft(["notes": [Any]()], to: draft)
    check(saved()?.count == 0, "card draft: removing the last pin empties it")
    check(spec("medium", 2, keys: [:], kind: "review")?.draft == nil, "card draft: a card without a draft file has none")
    try? FileManager.default.removeItem(atPath: draft)
}

// lane 19b: who has the keyboard (KeyFocus). The card takes it only under a mouse that moved there after the last key press, with no
// key for KeyFocus.quiet seconds; it gives it back when the mouse leaves; a note line keeps it; a click always takes it.
do {
    func look(_ k: inout KeyFocus, _ now: Double, inside: Bool, moved: Bool, key: Double, note: Bool = false, isKey: Bool? = nil, on: Bool = true) -> KeyFocus.Step {
        k.step(now: now, onScreen: on, inside: inside, moved: moved, secondsSinceKey: key, noteOpen: note, isKey: isKey ?? k.holding)
    }
    var k = KeyFocus()
    check(look(&k, 0, inside: true, moved: true, key: 30, on: false) == .none, "key focus: nothing before the card is on screen")
    k = KeyFocus()
    check(look(&k, 0, inside: false, moved: true, key: 30) == .none, "key focus: shown with the mouse elsewhere takes nothing")
    k = KeyFocus()
    check(look(&k, 0, inside: true, moved: false, key: 30) == .none && look(&k, 5, inside: true, moved: false, key: 35) == .none,
          "key focus: shown under a resting mouse takes nothing")
    check(look(&k, 6, inside: true, moved: true, key: 36) == .take && k.holding, "key focus: the mouse moves on the card = it takes the keyboard")
    check(look(&k, 6.1, inside: true, moved: true, key: 0.05) == .none, "key focus: taken once (its own keys do not make it let go)")
    check(look(&k, 6.2, inside: false, moved: true, key: 2) == .give && !k.holding, "key focus: the mouse leaves = the keyboard goes back")
    check(look(&k, 6.3, inside: false, moved: true, key: 2) == .none, "key focus: given back once")
    // typing elsewhere: a brush onto the card, typing goes on, typing stops, the mouse never moved again
    k = KeyFocus()
    check(look(&k, 10, inside: true, moved: true, key: 0.2) == .none, "key focus: a brush onto the card mid-word takes nothing")
    check(look(&k, 10.5, inside: true, moved: false, key: 0.1) == .none && look(&k, 13, inside: true, moved: false, key: 1.6) == .none,
          "key focus: typing on with the mouse lying on the card takes nothing, pauses included")
    check(look(&k, 60, inside: true, moved: false, key: 48) == .none, "key focus: typing stopped, the mouse did not move since: still nothing")
    check(look(&k, 61, inside: true, moved: true, key: 49) == .take, "key focus: then the mouse moves on the card = it takes the keyboard")
    // straight from the keyboard to the card: not within the quiet second, then yes without another move
    k = KeyFocus()
    check(look(&k, 20, inside: true, moved: true, key: 0.5) == .none, "key focus: half a second after the last key: not yet")
    check(look(&k, 20.4, inside: true, moved: false, key: 0.9) == .none && look(&k, 20.6, inside: true, moved: false, key: 1.1) == .take,
          "key focus: a second after the last key, the mouse moved since: taken")
    // leaving and coming back needs a new move on the card
    k = KeyFocus()
    _ = look(&k, 30, inside: true, moved: true, key: 0.2)
    _ = look(&k, 30.1, inside: false, moved: true, key: 0.3)
    check(look(&k, 40, inside: true, moved: false, key: 10) == .none, "key focus: a move from before it left the card does not count")
    // a note line keeps the keyboard while the mouse is away; it goes back when the line closes
    k = KeyFocus()
    _ = look(&k, 50, inside: true, moved: true, key: 30)
    check(look(&k, 50.1, inside: false, moved: true, key: 0.1, note: true) == .none && k.holding, "key focus: a note line open keeps the keyboard when the mouse leaves")
    check(look(&k, 50.2, inside: false, moved: false, key: 0.1, note: false) == .give, "key focus: the note line closes with the mouse away = given back")
    // the keyboard was taken away from outside (a click into another app)
    k = KeyFocus()
    _ = look(&k, 70, inside: true, moved: true, key: 30)
    check(look(&k, 70.1, inside: true, moved: false, key: 30, isKey: false) == .give && !k.holding, "key focus: the keyboard taken away is noticed")
    check(look(&k, 70.2, inside: true, moved: false, key: 30) == .none, "key focus: taken away = not taken straight back under a resting mouse")
    check(look(&k, 70.3, inside: true, moved: true, key: 30) == .take, "key focus: taken away, then the mouse moves on the card = taken again")
    // a click is always meant
    k = KeyFocus()
    check(k.click(onScreen: false) == .none, "key focus: a click before it is on screen takes nothing")
    check(k.click(onScreen: true) == .take && k.click(onScreen: true) == .none, "key focus: a click takes the keyboard, once")
    check(KeyFocus.quiet == 1.0, "key focus: the quiet time is one second")
}

// lane 22b: a key that went to another app with the mouse on the card is said on the card (the O key of test D)
do {
    check(KeyFocus.pressed(since: 0.004, last: 5.0) && KeyFocus.pressed(since: 0, last: 0), "missed key: a fresh press is seen")
    check(!KeyFocus.pressed(since: 5.0167, last: 5.0) && !KeyFocus.pressed(since: 0.0207, last: 0.004), "missed key: no press, nothing seen")
    var k = KeyFocus()
    check(k.missed(inside: true, pressed: true, arrivedAgo: 0.4, said: false), "missed key: a key right after he reached for the card: said")
    check(k.missed(inside: true, pressed: true, arrivedAgo: KeyFocus.reach, said: false), "missed key: up to 1.5 s after the mouse arrived")
    check(!k.missed(inside: true, pressed: true, arrivedAgo: 1.6, said: false), "missed key: the mouse resting there while he types: never said")
    check(!k.missed(inside: true, pressed: true, arrivedAgo: 0.4, said: true), "missed key: said at most once per card")
    check(!k.missed(inside: false, pressed: true, arrivedAgo: 0.4, said: false), "missed key: mouse elsewhere: never said (his typing is his)")
    check(!k.missed(inside: true, pressed: true, arrivedAgo: nil, said: false), "missed key: a card that appeared under a resting mouse: not said")
    check(!k.missed(inside: true, pressed: false, arrivedAgo: 0.4, said: false), "missed key: no key pressed: nothing said")
    check(KeyFocus.reach == 1.5, "missed key: he reached for the card = a key within 1.5 s of the mouse arriving")
    _ = k.click(onScreen: true)
    check(!k.missed(inside: true, pressed: true, arrivedAgo: 0.4, said: false), "missed key: the card has the keyboard: the key reached it")
}

// lane 22b: the card steps aside when he opens a page from it (GHOST_CARD_ASIDE=strip|stay, default strip; review round 2: no hide)
do {
    check(CardAside.mode([:]) == .strip && CardAside.mode(["GHOST_CARD_ASIDE": "nonsense"]) == .strip, "aside: strip unless he says otherwise")
    check(CardAside.mode(["GHOST_CARD_ASIDE": " Stay "]) == .stay && CardAside.mode(["GHOST_CARD_ASIDE": "strip"]) == .strip, "aside: stay and strip")
    check(CardAside.mode(["GHOST_CARD_ASIDE": "hide"]) == .strip, "aside: the old hide setting is a strip (hide undid itself)")
    check(CardAside.unknown(["GHOST_CARD_ASIDE": "hide"])?.contains("not a setting") == true, "aside: an unknown value is said")
    check(CardAside.unknown([:]) == nil && CardAside.unknown(["GHOST_CARD_ASIDE": "stay"]) == nil
          && CardAside.unknown(["GHOST_CARD_ASIDE": "STRIP"]) == nil, "aside: unset or a real setting says nothing")
    let vis = CGRect(x: 0, y: 25, width: 3440, height: 1390)
    let right = CGRect(x: 1720, y: 25, width: 1720, height: 1390), left = CGRect(x: 0, y: 25, width: 1720, height: 1390)
    let a = CardAside.stripFrame(visible: vis, browser: right, width: 720, height: 120)
    let b = CardAside.stripFrame(visible: vis, browser: left, width: 720, height: 120)
    let card = { (f: CGRect) in f.insetBy(dx: Card.margin, dy: Card.margin) }
    check(!card(a).intersects(right) && !card(b).intersects(left), "aside: the strip sits away from the browser window", "\(a) \(b)")
    check(near(Double(card(a).maxY), Double(vis.maxY - Card.edge)) && near(Double(card(b).maxY), Double(vis.maxY - Card.edge)),
          "aside: the strip sits at the bottom edge")
    check(card(a).width == 720 && card(a).height == 120, "aside: the strip keeps the size the page asked for")
    // lane 45: a browser window low on the screen: the bottom spots would cover where its page starts, so the strip goes to the top
    let laptop = CGRect(x: 0, y: 25, width: 1512, height: 957), low = CGRect(x: 400, y: 600, width: 700, height: 380)
    let lowStart = CGRect(x: low.minX, y: low.minY, width: CardAside.pageStart.width, height: CardAside.pageStart.height)
    let c = CardAside.stripFrame(visible: laptop, browser: low, width: 720, height: 64)
    check(!card(c).intersects(lowStart) && laptop.contains(card(c)), "aside: the strip never covers where the page starts", "\(c)")
    check(near(Double(card(c).minY), Double(laptop.minY + Card.edge)), "aside: a low browser window sends the strip to the top edge", "\(c)")
    let full = CardAside.stripFrame(visible: vis, browser: vis, width: 720, height: 120)
    check(near(Double(card(full).maxY), Double(vis.maxY - Card.edge)), "aside: a maximized browser keeps the strip at the bottom edge")
    let none = CardAside.stripFrame(visible: vis, browser: nil, width: 720, height: 120)
    check(near(Double(card(none).maxX), Double(vis.maxX - Card.edge)), "aside: no browser known = the right side, where the card docks")
    let huge = CardAside.stripFrame(visible: CGRect(x: 0, y: 25, width: 1000, height: 700), browser: nil, width: 4000, height: 2000)
    check(card(huge).width <= 1000 - 2 * Card.edge && card(huge).height <= 700 - 2 * Card.edge, "aside: never larger than the screen")
}

// lane 22b: the small cards report how long the note took, as the picker does; only with a note that was sent
do {
    let d = CGSize(width: 3440, height: 1440), r = CGRect(x: 0, y: 0, width: 100, height: 100)
    func out(_ a: [String: Any], timedOut: Bool = false) -> [String: Any] {
        Card.output(pickId: "f1", project: "shop", answer: a, shownAt: "t", display: d, card: r, timedOut: timedOut, msOpen: 10, count: 2)
    }
    for result in ["sent", "later", "never", "closed", "failed"] {
        let fields: [String: Any] = ["chosen": 1, "feedback": result, "starred": true, "preview": "private", "note": "private"]
        let reply = out(fields)
        check(reply["feedback"] as? String == result && reply["starred"] as? Bool == true &&
              reply["preview"] as? String == "private" && reply["note"] as? String == "private",
              "Preserve feedback result, star and preview for \(result)")
        let expired = out(fields, timedOut: true)
        check(expired["timed_out"] as? Bool == true && expired["feedback"] == nil && expired["starred"] == nil,
              "A timeout cannot claim a feedback choice")
    }
    var calls = [[String]]()
    func fake(_ args: [String], _ seconds: Int) -> Bool {
        calls.append(args)
        check(seconds == 8, "Limit the star command to eight seconds")
        return true
    }
    check(FeedbackStar.act("direct", run: fake) == "starred" && calls.count == 1 &&
          calls[0].prefix(5) == ["gh","api","-X","PUT","/user/starred/" + FeedbackStar.repo][...],
          "Only issue the signed-in star PUT on a direct click")
    calls.removeAll()
    check(FeedbackStar.act("page", run: fake) == "opened" &&
          calls == [["/usr/bin/open","https://github.com/" + FeedbackStar.repo]], "Open only the fixed repo page in page mode")
    calls.removeAll()
    check(FeedbackStar.act("direct") { args, _ in calls.append(args); return args.first == "/usr/bin/open" } == "failed" &&
          calls.count == 1 && calls[0].first == "gh", "Return failed after one gh call even when the browser could open")
    calls.removeAll()
    check(FeedbackStar.act("direct") { args, _ in calls.append(args); return false } == "failed" &&
          calls.count == 1 && calls[0].first == "gh", "Return failed after one gh call and never try the opener in direct mode")
    check(FeedbackStar.act("page") { _, _ in false } == "failed", "Say failed when the repo page cannot open: fix FeedbackStar.act")
    calls.removeAll()
    check(FeedbackStar.act("direct", closed: { true }) { args, _ in calls.append(args); return false } == "failed" && calls.count == 1,
          "Never open a browser after the person closed the card: fix FeedbackStar.act")
    let draft = NSTemporaryDirectory() + "ghost-star-\(ProcessInfo.processInfo.processIdentifier)/feedback.json"
    try? FileManager.default.createDirectory(atPath: (draft as NSString).deletingLastPathComponent, withIntermediateDirectories: true)
    func saved() -> [String: Any]? {
        guard let d = FileManager.default.contents(atPath: draft), let o = try? JSONSerialization.jsonObject(with: d) as? [String: Any] else { return nil }
        return (o["notes"] as? [[String: Any]])?.first
    }
    var got = [[String: Any]]()
    FeedbackStar.close(["feedback": "later", "starred": false], draft: draft) { got.append($0 ?? [:]) }
    check(got.count == 1 && saved() == nil && !FeedbackStar.closed, "With no star on its way the answer goes out at once: fix FeedbackStar.close")
    for (result, starred) in [("starred", true), ("failed", false)] {
        got.removeAll()
        FeedbackStar.begin(1)
        FeedbackStar.begin(2)
        FeedbackStar.close(["feedback": "closed", "starred": false], draft: draft) { got.append($0 ?? [:]) }
        check(got.isEmpty && saved()?["feedback"] as? String == "closed" && FeedbackStar.closed,
              "Save the answer, then wait for the star: fix FeedbackStar.close")
        FeedbackStar.settle("failed", attempt: 1)
        check(got.isEmpty && FeedbackStar.waiting, "Ignore the previous click in FeedbackStar.settle while closing")
        FeedbackStar.settle(result, attempt: 2)
        check(got.count == 1 && got[0]["feedback"] as? String == "closed" && got[0]["starred"] as? Bool == starred && !FeedbackStar.waiting,
              "Record a star that lands after the close, once (\(result)): fix FeedbackStar.settle")
        FeedbackStar.settle(result, attempt: 2)
        check(got.count == 1, "Answer only once: fix FeedbackStar.settle")
    }
    try? FileManager.default.removeItem(atPath: (draft as NSString).deletingLastPathComponent)
    calls.removeAll()
    check(FeedbackStar.act("", run: fake) == "failed" && calls.isEmpty, "Require a star request before any external action")
    check((out(["chosen": 1, "note": "taller", "ms_to_note": 3100])["ms_to_note"] as? Int) == 3100, "card note time: sent with the note")
    check(out(["chosen": 1, "ms_to_note": 3100])["ms_to_note"] == nil, "card note time: no note, no note time")
    check(out(["chosen": 1, "note": "   ", "ms_to_note": 3100])["ms_to_note"] == nil, "card note time: a blank note sends no note time")
    check(out(["chosen": 1, "note": "taller", "ms_to_note": 3100], timedOut: true)["ms_to_note"] == nil, "card note time: never on a timeout")
    check(out(["chosen": 1, "note": "taller", "ms_to_note": -5])["ms_to_note"] == nil, "card note time: a negative time is dropped")
}

// Exercise the shipped picker API without WebKit. Only the DOM and output bridge are stand-ins.
import JavaScriptCore
if let page = try? String(contentsOfFile: "card.html", encoding: .utf8),
   let start = page.range(of: "const FEEDBACK ="),
   let end = page.range(of: "const SLAB ="),
   let api = page.range(of: "const GHOST_API ="),
   let export = page.range(of: "window.GHOST ="),
   let js = JSContext() {
    let setup = """
    const C = {kind:'feedback', choices:Array(5).fill({reason:'why'}), scrub:[], limit:500, version:'test',macos:'test',inbox:'fake'};
    const done=false, root={querySelectorAll:()=>[]}, posts=[];
    let result=null, body=null, shook=false;
    const field = {value:'',textContent:'',setAttribute(){},classList:{add(c){if(c==='shake') shook=true},remove(){},toggle(){}}};
    const $=s=>s==='[data-star]'?null:s==='[data-stage]'?stage:field, stage={classList:field.classList}, LABEL=i=>String(i);
    function answer(i, extra){result=[i,extra.feedback];}
    function pressFlashEl(){} function followSize(){} function setTimeout(){} function clearTimeout(){}
    function AbortController(){} function post(m){posts.push(m);}
    async function fetch(url,options){body=JSON.parse(options.body);return {status:200,json:async()=>({ok:true})};}
    """
    js.evaluateScript(setup + String(page[start.lowerBound..<end.lowerBound]) + String(page[api.lowerBound..<export.lowerBound]))
    check(js.evaluateScript("GHOST_API.press('return'); result===null && body===null && shook").toBool(),
          "Shake without sending until a choice is selected")
    for i in 1...5 {
        check(js.evaluateScript("GHOST_API.press('\(i)'); selected===\(i-1) && result===null && body===null").toBool(),
              "Select with \(i) without sending")
    }
    check(js.evaluateScript("GHOST_API.press('space'); result[1]==='later'").toBool(), "Map Space to Later")
    js.evaluateScript("result=null; GHOST_API.press('return')")
    check(js.evaluateScript("body.answer==='4: why' && feedbackResult==='sent' && result===null").toBool(),
          "Send only the selection on Return and await acknowledgement")
    check(js.evaluateScript("GHOST_API.press('escape'); result[0]===4 && result[1]==='sent'").toBool(),
          "Close the thank-you screen with Escape preserving the acknowledged result")
} else {
    check(false, "Load the shipped picker API from card.html")
}
print(failures == 0 ? "ALL \(count) CHECKS PASSED" : "\(failures) of \(count) CHECKS FAILED")
exit(failures == 0 ? 0 : 1)
