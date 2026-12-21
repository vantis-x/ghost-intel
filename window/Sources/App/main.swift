import AppKit
import Carbon.HIToolbox
import Foundation

func fail(_ msg: String) -> Never {
    FileHandle.standardError.write(Data(("ghost: " + msg + "\n").utf8))
    exit(2)
}

let usage = """
usage:
  ghost show   --moment <moment.json> [--opacity 0.8] [--timeout SECONDS] [--note] [--touch FILE]
               (--touch: the file's time is set whenever the mouse moves, so the queue can tell the person is still there)
  ghost render --moment <moment.json> --out <png> [--bg <png>] [--size 3440x1440] [--opacity 0.8] [--hover N|none | --mouse X,Y] [--expand] [--check-scroll]
               [--note [--note-open CARD] [--note-text "..."] [--check-note]]      (CARD counts from 0, like --hover)
  ghost pill --waiting <waiting.json>       (lane 20b: the "N waiting" pill at the top right; a click runs its open command)
  ghost pill-render --count N --out <png> [--size 1440x900] [--theme dark|light]
  ghost card-render --moment <moment.json with a card block> --out <png> [--size 3440x1440] [--theme dark|light] [--at SECONDS] [--bg <png>] [--crop]
               (a moment with a "card" block makes `ghost show` open the card window instead of the picker)
"""

var args = Array(CommandLine.arguments.dropFirst())
guard let cmd = args.first else { fail(usage) }
args.removeFirst()
func opt(_ name: String) -> String? {
    guard let i = args.firstIndex(of: name), i + 1 < args.count else { return nil }
    return args[i + 1]
}
// Test-only: the card window's keyboard rule, with no window on screen (tests/test_card_window.py).
if cmd == "card-focus-selfcheck" { print(cardFocusSelfcheck()); exit(0) }
// Test-only (lane 22b): the card stepping aside when a page is opened from it, with no window on screen and nothing opened.
if cmd == "card-aside-selfcheck" { print(cardAsideSelfcheck()); exit(0) }
// Test-only: the live note field with no window (test-render.sh runs it).
if cmd == "note-selfcheck" { exit(noteSelfcheck(png: args.first) ? 0 : 1) }
// Test-only helpers for test-hotkey.sh. They use F19 (never Esc) so they cannot take Esc from anyone.
if cmd == "hotkey-hold" || cmd == "hotkey-selfcheck" {
    let hk = EscapeHotKey(keyCode: UInt32(kVK_F19))
    if cmd == "hotkey-selfcheck" {   // one process: a duplicate is refused while held, and accepted after release()
        let other = EscapeHotKey(keyCode: UInt32(kVK_F19))
        let a = hk.register(), dupWhileHeld = other.register()
        // a key someone else holds is asked for once, not on every tick
        let late = EscapeHotKey(keyCode: UInt32(kVK_F19))
        let firstNo = late.hold(true)
        for _ in 0..<100 { late.hold(true) }
        late.hold(false); late.hold(true)
        let askedOnce = !firstNo && late.attempts == 1
        hk.release()
        let afterRelease = other.register(); other.release()
        // two different keys at once (Esc and Tab in the picker): a press reaches only its own key, also after the other let go
        let one = EscapeHotKey(keyCode: UInt32(kVK_F19)), two = EscapeHotKey(keyCode: UInt32(kVK_F18))
        var heard: [Int] = []
        one.onPress = { heard.append(1) }
        two.onPress = { heard.append(2) }
        let both = one.register() && two.register()
        one.simulatePress(); two.simulatePress()
        two.release(); one.simulatePress(); two.simulatePress()
        one.release()
        let routed = both && heard == [1, 2, 1]
        let good = a && !dupWhileHeld && afterRelease && routed && askedOnce
        print(good ? "selfcheck ok" : "selfcheck FAILED held=\(a) dupWhileHeld=\(dupWhileHeld) afterRelease=\(afterRelease) both=\(both) heard=\(heard) attempts=\(late.attempts)")
        exit(good ? 0 : 1)
    }
    ExitGuard.install(hk)
    guard hk.register() else { print("could not register"); exit(1) }
    print("held"); fflush(stdout)
    RunLoop.main.run(until: Date().addingTimeInterval(Double(args.first ?? "5") ?? 5))
    exit(0)
}
// Lane 20b: the waiting pill (Pill.swift), and the Open rule's self-check. Neither needs a moment.
if cmd == "pill" {
    guard let f = opt("--waiting") else { fail("pill needs --waiting <file>") }
    PillLive(file: f).run()
}
if cmd == "pill-render" {
    guard let out = opt("--out") else { fail("pill-render needs --out <png>") }
    var size = CGSize(width: 1440, height: 900)
    if let s = opt("--size") {
        let p = s.lowercased().split(separator: "x").compactMap { Double($0) }
        guard p.count == 2, p[0] >= 320, p[1] >= 200 else { fail("--size must look like 1440x900") }
        size = CGSize(width: p[0], height: p[1])
    }
    do { try pillRender(count: Int(opt("--count") ?? "1") ?? 1, out: out, display: size, light: opt("--theme") == "light"); print(out) } catch { fail("\(error)") }
    exit(0)
}
if cmd == "card-open-selfcheck" { let r = CardOpen.selfcheck(); print(r); exit(r == "open ok" ? 0 : 1) }
guard let momentPath = opt("--moment") else { fail("--moment is required\n" + usage) }
let moment: Moment
let momentData: Data
do { momentData = try Data(contentsOf: URL(fileURLWithPath: momentPath)); moment = try Moment.parse(momentData) } catch { fail("\(error)") }
// lane 14: a moment with a "card" block is one solid card window (CardWindow.swift), not the picker
let rawMoment = ((try? JSONSerialization.jsonObject(with: momentData)) as? [String: Any]) ?? [:]
let cardSpec: CardSpec?
do { cardSpec = try CardSpec.parse(rawMoment) } catch { fail("\(error)") }
func sizeOpt(_ d: CGSize) -> CGSize {
    guard let s = opt("--size") else { return d }
    let p = s.lowercased().split(separator: "x").compactMap { Double($0) }
    guard p.count == 2, p[0] >= 320, p[1] >= 400 else { fail("--size must look like 3440x1440") }
    return CGSize(width: p[0], height: p[1])
}
if let spec = cardSpec, cmd == "show" {
    let live = CardLive(moment: moment, raw: rawMoment, spec: spec)
    live.timeout = Double(opt("--timeout") ?? "0") ?? 0
    live.touchPath = opt("--touch")
    live.run()
}
// Test-only (tests/test_card_window.py): the card page with no window.
if cmd == "card-eval" {
    guard let spec = cardSpec, let a = opt("--first"), let b = opt("--then") else { fail("card-eval needs a card moment, --first and --then") }
    do {
        let first = try String(contentsOfFile: a, encoding: .utf8), then = try String(contentsOfFile: b, encoding: .utf8)
        print(try CardRender(spec: spec, raw: rawMoment, display: CGSize(width: 1440, height: 900)).evaluate(first: first, then: then))
    } catch { fail("\(error)") }
    exit(0)
}
if cmd == "card-render" {
    guard let spec = cardSpec else { fail("card-render needs a moment with a card block") }
    guard let out = opt("--out") else { fail("--out is required\n" + usage) }
    let r = CardRender(spec: spec, raw: rawMoment, display: sizeOpt(CGSize(width: 3440, height: 1440)))
    r.theme = opt("--theme") == "light" ? "light" : "dark"
    r.at = opt("--at").flatMap { Double($0) }
    r.bgPath = opt("--bg")
    r.crop = args.contains("--crop")
    do { try r.render(to: out); print(out) } catch { fail("\(error)") }
    exit(0)
}
let opacity = CGFloat(Double(opt("--opacity") ?? "0.8") ?? 0.8)
guard (0.1...1.0).contains(Double(opacity)) else { fail("--opacity must be between 0.1 and 1") }

switch cmd {
case "show":
    let live = Live(moment: moment, opacity: opacity)
    live.timeout = Double(opt("--timeout") ?? "0") ?? 0
    live.noteMode = args.contains("--note")
    live.touchPath = opt("--touch")
    live.run()
case "render":
    guard let out = opt("--out") else { fail("--out is required\n" + usage) }
    var size = CGSize(width: 3440, height: 1440)
    if let s = opt("--size") {
        let p = s.lowercased().split(separator: "x").compactMap { Double($0) }
        guard p.count == 2, p[0] >= 600, p[1] >= 400 else { fail("--size must look like 3440x1440") }
        size = CGSize(width: p[0], height: p[1])
    }
    var hoverCard = opt("--hover").flatMap { Int($0) }
    var doneHotFlag = false
    var laterHotFlag = false
    var noneHot = opt("--hover") == "none"
    var mouse: CGPoint? = nil
    if let m = opt("--mouse") {        // draw what the live window draws for a mouse at X,Y (same Hover function)
        let xy = m.split(separator: ",").compactMap { Double($0) }
        guard xy.count == 2 else { fail("--mouse must look like 1720,700") }
        let cards = Layout.cards(display: size, count: moment.options.count)
        let doneR = moment.doneLabel == nil ? CGRect.zero : Layout.doneControl(display: size, cards: cards)
        let laterR = moment.canLater ? Layout.laterControl(display: size, cards: cards, done: moment.doneLabel != nil) : CGRect.zero
        let hs = Hover.state(at: CGPoint(x: xy[0], y: xy[1]), cards: cards, none: Layout.noneControl(display: size, cards: cards), done: doneR, later: laterR)
        laterHotFlag = hs.later
        hoverCard = hs.card >= 0 ? hs.card : nil
        noneHot = hs.none
        doneHotFlag = hs.done
        mouse = CGPoint(x: xy[0], y: xy[1])
    }
    let r = Renderer(moment: moment, display: size, opacity: opacity, hover: hoverCard, bgPath: opt("--bg"))
    r.noneHot = noneHot
    r.doneHot = doneHotFlag
    r.laterHot = laterHotFlag
    r.expand = args.contains("--expand")
    r.checkScroll = args.contains("--check-scroll")
    r.noteMode = args.contains("--note")
    r.checkNote = args.contains("--check-note")
    if let p = mouse, let i = hoverCard {
        r.pillHot = Layout.addNotePill(for: Layout.cards(display: size, count: moment.options.count)[i]).contains(p)
    }
    if args.contains("--note-open") || args.contains("--note-text") {
        guard r.noteMode else { fail("--note-open and --note-text need --note") }
        guard let n = opt("--note-open").flatMap({ Int($0) }), moment.options.indices.contains(n) else {
            fail("--note-open must be a card number from 0 to \(moment.options.count - 1)")
        }
        r.noteOpen = n
        r.noteText = opt("--note-text") ?? ""
    }
    do { try r.render(to: out); print(out) } catch { fail("\(error)") }
default:
    fail(usage)
}
