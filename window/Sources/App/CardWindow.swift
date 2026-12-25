import AppKit
import WebKit

/// One solid card window (lane 14). `ghost show` runs this when the moment carries a "card" block; `ghost card-render` draws the same
/// page offscreen to a PNG (the pictures and the render checks). The page is window/card.html as ghost/cards.py filled it in.
///
/// Rules it keeps:
/// - lane 19b: the window has the keyboard only while the mouse is on the card (hover + key works, no click needed), and it registers
///   NO system-wide key. When it takes it and when it gives it back is decided by KeyFocus (Core/Card.swift): never on appearing,
///   never mid-typing, back to the person's app the moment the mouse leaves. Its keys are read by the page, which drops every key
///   until the window has told it the keyboard is its own (GHOST.focus), so nothing typed elsewhere ever answers a card.
/// - clicks in the margin around the card (its shadow) pass through to what is under it.
/// - the mouse is read by the window (it reaches the page even when the window is not key) and every movement touches --touch, so the
///   queue knows the person is here (ghost/window.py), exactly like the picker.
/// - it arrives on a spring under 300 ms and leaves in 180 ms (card.html); with Reduce Motion it only fades.
class CardPanel: NSPanel {                      // not final: the self-check stands a recording panel on it (SpyPanel)
    // a non-activating panel: it takes the keys without making ghost the front app (canBecomeKey: below, with giveKeyboardBack)
    override var canBecomeMain: Bool { false }

    var onClick: (() -> Void)?                     // a click on the card: told to the live window before the page gets the click

    /// Take the keyboard. Only CardLive.keyboard(_:) calls this, when KeyFocus says so.
    func takeKeyboard() {
        makeKey()
        _ = makeFirstResponder(contentView)
    }

    /// Lane 19d: while true the card refuses the keyboard, so AppKit cannot hand it straight back to the card while it is being given away.
    var refusesKeyboard = false
    override var canBecomeKey: Bool { !refusesKeyboard }

    /// How the keyboard leaves: the live window uses KeyCatcher; the self-check stands in a recorder.
    lazy var handBack: (CardPanel) -> Void = { KeyCatcher.shared.handBack(from: $0) }

    /// Give the keyboard back to the app the person is in, WITHOUT the card leaving the screen (lane 19d, row 16: taking the card off
    /// screen and putting it back made it visibly go away and pop back up on his screen, every time the mouse left it). The card is
    /// never ordered out or re-ordered here: an invisible helper window takes the keyboard for a moment and is the one put away.
    func giveKeyboardBack() {
        guard isKeyWindow else { return }
        handBack(self)
    }

    override func sendEvent(_ event: NSEvent) {
        if event.type == .leftMouseDown { onClick?() }
        super.sendEvent(event)
    }
    /// There is no Edit menu in this process, so copy, paste and friends in a note line are wired here (as in the picker's note field).
    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if event.modifierFlags.intersection([.command, .option, .control]) == .command {
            let actions: [String: Selector] = ["v": #selector(NSText.paste(_:)), "c": #selector(NSText.copy(_:)),
                                               "x": #selector(NSText.cut(_:)), "a": #selector(NSText.selectAll(_:))]
            if let a = actions[event.charactersIgnoringModifiers ?? ""], firstResponder?.tryToPerform(a, with: self) == true { return true }
        }
        return super.performKeyEquivalent(with: event)
    }

    /// The card's window, not yet on screen. The non-activating style means a click gives it the keyboard without making ghost the front app.
    static func make(_ rect: CGRect) -> CardPanel {
        let p = CardPanel(contentRect: rect, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        p.isOpaque = false
        p.backgroundColor = .clear
        p.hasShadow = false                                       // the page draws the window's own shadow in the margin
        p.level = .screenSaver
        p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        p.hidesOnDeactivate = false
        p.isReleasedWhenClosed = false
        return p
    }
}

/// The first click on a card that does not have the keyboard still answers it.
final class CardWebView: WKWebView {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

/// Lane 19d: where the card's keyboard goes on its way back to the person's app. A 1 x 1 point, fully see-through, non-activating panel
/// that ignores the mouse. Handing back: the card refuses the keyboard, the catcher is put in front and made key (the card loses the
/// keyboard without moving), then the catcher is put away: ordering out a key window of an app that is not the front app hands the
/// keyboard back to the front app (the same AppKit behaviour lane 19b relied on, now on a window nobody can see). The card itself is
/// never ordered out, so nothing on screen changes and no animation plays again.
final class KeyCatcher {
    static let shared = KeyCatcher()
    lazy var panel: NSPanel = {
        let p = CatcherPanel(contentRect: CGRect(x: 0, y: 0, width: 1, height: 1), styleMask: [.borderless, .nonactivatingPanel],
                             backing: .buffered, defer: true)
        p.isOpaque = false
        p.backgroundColor = .clear
        p.alphaValue = 0
        p.hasShadow = false
        p.ignoresMouseEvents = true
        p.level = .screenSaver
        p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        p.hidesOnDeactivate = false
        p.isReleasedWhenClosed = false
        p.animationBehavior = .none
        return p
    }()
    final class CatcherPanel: NSPanel {
        override var canBecomeKey: Bool { true }
        override var canBecomeMain: Bool { false }
    }

    func handBack(from card: CardPanel) {
        card.refusesKeyboard = true
        panel.setFrameOrigin(CGPoint(x: card.frame.minX, y: card.frame.minY))       // in the card's clear margin, on the card's screen
        panel.orderFrontRegardless()
        panel.makeKey()
        panel.orderOut(nil)
        DispatchQueue.main.async { card.refusesKeyboard = false }                    // the next take works as before
    }
}

/// Test only: a card panel that writes down "take" and "give" where the real one touches the keyboard, and is never put on screen.
/// Lane 19d: it counts every time the card would be ordered out or put in front again after it appeared (the old hand-back did both,
/// and this panel used to swallow them silently, which is how row 16 slipped through). Its giveKeyboardBack is the REAL one; only the
/// hand-back step (the catcher) is recorded instead of run.
final class SpyPanel: CardPanel {
    var log: [String] = []
    var key = false
    var orderedOut = 0, frontCalls = 0
    override var isKeyWindow: Bool { key }
    override func takeKeyboard() { key = true; log.append("take") }
    override func orderFrontRegardless() { frontCalls += 1 }
    override func orderOut(_ sender: Any?) { orderedOut += 1 }
    func record() { handBack = { [unowned self] _ in self.key = false; self.log.append("give") } }
}

/// Test only (`ghost card-focus-selfcheck`): the REAL live window (its appear, tick, click and message handling) run through a set of
/// scenes with the mouse, the clock and the last key press given by the test, and a SpyPanel in place of the keyboard. Nothing is put
/// on screen and no key is taken. -> one JSON line: for each scene, what the window did, in order.
func cardFocusSelfcheck() -> String {
    NSApplication.shared.setActivationPolicy(.prohibited)
    let real = CardPanel.make(CGRect(x: 0, y: 0, width: 400, height: 300))
    let web = CardWebView(frame: CGRect(x: 0, y: 0, width: 400, height: 300), configuration: WKWebViewConfiguration())
    real.contentView = web
    let on = CGPoint(x: 1200, y: 700), on2 = CGPoint(x: 1210, y: 705), off = CGPoint(x: 100, y: 100)
    var scenes: [String: [String]] = [:]

    final class Stage {
        let live: CardLive, spy: SpyPanel
        var mouse = CGPoint(x: 100, y: 100), now = 1000.0, keyAt = 0.0     // keyAt = when the last key was pressed anywhere
        var missed = 0                                                      // lane 22b: how often the page was told a key went elsewhere
        init() {
            let spec = CardSpec(kind: "ship", size: "small", width: 476, count: 2, keys: [:], html: "<html></html>")
            live = CardLive(moment: Moment(pickId: "f1", project: "shop", question: "q", options: []), raw: [:], spec: spec)
            spy = SpyPanel(contentRect: CGRect(x: 1000, y: 500, width: 572, height: 396), styleMask: [.borderless, .nonactivatingPanel],
                           backing: .buffered, defer: true)                 // the card itself: x 1048...1524, y 548...848
            live.panel = spy
            spy.record()
            spy.onClick = { [unowned live] in live.clicked() }
            live.mouseLocation = { [unowned self] in self.mouse }
            live.clock = { [unowned self] in self.now }
            live.secondsSinceKey = { [unowned self] in self.now - self.keyAt }
            live.toPage = { [unowned self] js in
                if js.contains("GHOST.focus(") { self.spy.log.append("page:focus") }
                if js.contains("GHOST.blur(") { self.spy.log.append("page:blur") }
                if js.contains("GHOST.missed(") { self.missed += 1 }       // counted apart: the scenes above stay as lane 19b pinned them
            }
        }
        /// Time passes (the window ticks 60 times a second); the mouse ends at `to` (nil = it does not move); typing = keys keep
        /// being pressed in another app all the while. -> everything the window did since the last time this was read (so what
        /// appear() or a click did just before is in it too).
        func pass(_ seconds: Double, to: CGPoint? = nil, typing: Bool = false) -> [String] {
            let n = max(1, Int((seconds * 60).rounded()))
            for i in 1...n {
                now += 1.0 / 60
                if let t = to, i == 1 { mouse = t }
                if typing { keyAt = now }
                live.tick()
            }
            defer { spy.log = [] }
            return spy.log
        }
    }
    var stages: [Stage] = []                                                 // every card that appeared (lane 19d counts)
    /// A card that has just appeared with the mouse at p. What appear() itself did stays in the log for the scene that follows.
    func shown(at p: CGPoint) -> Stage { let s = Stage(); s.mouse = p; s.live.appear(); stages.append(s); return s }

    var s = Stage()
    scenes["not_on_screen_yet_mouse_moves_on_it"] = s.pass(0.1, to: on) + s.pass(0.1, to: on2)
    s = shown(at: off)
    scenes["shown_mouse_elsewhere"] = s.pass(3)
    scenes["mouse_moves_onto_it"] = s.pass(0.1, to: on)
    scenes["mouse_keeps_moving_on_it"] = s.pass(0.1, to: on2) + s.pass(0.1, to: on)
    scenes["mouse_leaves"] = s.pass(0.1, to: off)
    scenes["brushed_across_and_out"] = s.pass(0.05, to: on) + s.pass(0.05, to: off)
    s = shown(at: on)
    scenes["shown_under_a_resting_mouse"] = s.pass(3)
    s = shown(at: off)
    scenes["typing_elsewhere_mouse_brushes_onto_it"] = s.pass(2, typing: true) + s.pass(0.1, to: on, typing: true)
    var typed: [String] = []
    for _ in 0..<4 { typed += s.pass(1.5, typing: true) + s.pass(1.6) }       // words, and pauses longer than the quiet second
    scenes["he_types_on_mouse_resting_on_it"] = typed
    scenes["typing_stopped_mouse_still_resting"] = s.pass(30)
    scenes["then_he_moves_the_mouse_on_it"] = s.pass(0.1, to: on2)
    s = shown(at: off)
    scenes["moved_onto_it_right_after_typing"] = s.pass(2, typing: true) + s.pass(0.5, to: on)
    scenes["a_second_after_the_last_key"] = s.pass(0.6)
    s = shown(at: off)
    let beforeClick = s.pass(1, typing: true)
    s.mouse = on; s.keyAt = s.now
    s.spy.onClick?()                                                         // what CardPanel.sendEvent does on a mouse down
    scenes["a_click_on_it_while_typing"] = beforeClick + s.spy.log
    s = shown(at: off)
    _ = s.pass(0.1, to: on)
    s.live.handle(["type": "note", "open": true])
    scenes["note_line_open_mouse_leaves"] = s.pass(0.5, to: off, typing: true)
    s.live.handle(["type": "note", "open": false])
    scenes["note_line_closed_mouse_outside"] = s.pass(0.1)
    s = shown(at: off)
    _ = s.pass(0.1, to: on)
    s.spy.key = false                                                        // the system took the keyboard away
    scenes["he_clicked_into_another_app"] = s.pass(0.1)
    // lane 19c: a note line open when he clicks into another app. The line lets go of the keyboard with the card, so a later brush of
    // the mouse across the card and out hands the keyboard back (it used to keep it, and his typing went into the note)
    s = shown(at: off)
    _ = s.pass(0.1, to: on)
    s.live.handle(["type": "note", "open": true])
    s.spy.key = false
    scenes["note_line_open_he_clicked_into_another_app"] = s.pass(0.1)
    _ = s.pass(2)
    scenes["then_brushed_across_and_out"] = s.pass(0.05, to: on2) + s.pass(0.05, to: off)

    // lane 22b: the "key not taken" hint (KeyFocus.missed): once per card, only for a key right after he reached for the card, never for
    // typing with the mouse resting on it. Counted apart from the scenes above, which stay as lane 19b pinned them.
    var missed: [String: Int] = [:]
    s = shown(at: off)
    _ = s.pass(2, typing: true)
    missed["key_with_the_mouse_elsewhere"] = s.missed
    _ = s.pass(0.3, to: on, typing: true)                                   // he reaches for the card and presses keys: they go elsewhere
    missed["reached_for_the_card_then_pressed_a_key"] = s.missed
    _ = s.pass(3, typing: true)                                              // ...and types on, the mouse resting there
    missed["then_typed_on_with_the_mouse_resting_there"] = s.missed
    s = shown(at: on)
    _ = s.pass(3, typing: true)
    missed["typing_under_a_card_that_appeared_under_the_mouse"] = s.missed
    s = shown(at: off)
    _ = s.pass(0.1, to: on)                                                  // taken (no key for a long time): a key reaches the card itself
    missed["key_while_the_card_has_the_keyboard"] = { _ = s.pass(0.5, typing: true); return s.missed }()
    s.spy.key = false                                                        // he clicked into another app: the keyboard went back
    _ = s.pass(2)                                                            // the mouse rests on the card...
    _ = s.pass(1, typing: true)                                              // ...while he types there, long after it arrived
    missed["typing_after_the_mouse_rested_there_a_while"] = s.missed

    // lane 19d: between appearing and the answer the card is never ordered out, and put in front once (by appear) and never again
    let out = stages.reduce(0) { $0 + $1.spy.orderedOut }, again = stages.reduce(0) { $0 + max(0, $1.spy.frontCalls - 1) }
    let viaOther: Bool = {
        let card = CardPanel.make(CGRect(x: 0, y: 0, width: 10, height: 10))
        return card.canBecomeKey && { card.refusesKeyboard = true; return !card.canBecomeKey }() && KeyCatcher.shared.panel.canBecomeKey
            && KeyCatcher.shared.panel !== card && KeyCatcher.shared.panel.alphaValue == 0 && KeyCatcher.shared.panel.ignoresMouseEvents
    }()
    return Output.line(["card_ordered_out": out, "card_ordered_front_again": again, "keys_go_back_through_another_window": viaOther,
                        "can_take_keys_without_a_click": real.canBecomeKey, "first_click_reaches_page": web.acceptsFirstMouse(for: nil),
                        "quiet_s": KeyFocus.quiet, "scenes": scenes, "missed": missed])
}

/// Test only (`ghost card-aside-selfcheck`, lane 22b): the REAL live window (its open, size, tick and appear handling) on his screen
/// size with a browser window on the right half, for each GHOST_CARD_ASIDE setting. A SpyPanel stands in for the window (never on
/// screen) and nothing is opened: the opener only counts. -> one JSON line: what the page was told, the card's height and place.
func cardAsideSelfcheck() -> String {
    NSApplication.shared.setActivationPolicy(.prohibited)
    let frame = CGRect(x: 0, y: 0, width: 3440, height: 1440), visible = CGRect(x: 0, y: 0, width: 3440, height: 1415)   // Cocoa: menu bar on top
    let browser = CGRect(x: 1720, y: 25, width: 1720, height: 1390)                  // top-left points: the right half, under the menu bar
    var opened = 0, orderedOut = 0
    var out: [String: Any] = [:]
    for mode in [CardAside.Mode.strip, .stay] {
        let raw: [String: Any] = ["card": ["details": ["open": ["after": "http://localhost:3000/"]]]]
        let spec = CardSpec(kind: "loopback", size: "medium", width: 1240, count: 2, keys: [:], html: "<html></html>")
        let live = CardLive(moment: Moment(pickId: "f1", project: "shop", question: "q", options: []), raw: raw, spec: spec)
        let spy = SpyPanel(contentRect: CGRect(x: 0, y: 0, width: 1336, height: 696), styleMask: [.borderless, .nonactivatingPanel],
                           backing: .buffered, defer: true)
        spy.record()
        var page: [String] = [], mouse = CGPoint(x: 10, y: 10), now = 1000.0
        live.panel = spy
        live.aside = mode
        live.screenRects = { (frame, visible) }
        live.browserRect = { _ in browser }
        live.openURL = { _ in opened += 1 }
        live.mouseLocation = { mouse }
        live.clock = { now }
        live.secondsSinceKey = { 1000 }
        live.toPage = { js in
            if js.contains("GHOST.aside(true)") { page.append("aside:true") }
            if js.contains("GHOST.aside(false)") { page.append("aside:false") }
        }
        live.handle(["type": "size", "w": 1336.0, "h": 800.0])                 // the full card: docked top right, and on screen
        let full = spy.frame
        live.tick()
        live.handle(["type": "open", "url": "http://localhost:3000/"])
        if live.asideOn { live.handle(["type": "size", "w": 816.0, "h": 192.0]) }   // the page answers GHOST.aside(true) with its strip size
        let asidePage = page
        let strip = spy.frame
        let tl = CGRect(x: strip.minX - frame.minX, y: frame.maxY - strip.maxY, width: strip.width, height: strip.height)
            .insetBy(dx: Card.margin, dy: Card.margin)
        page = []
        mouse = CGPoint(x: strip.midX, y: strip.midY); now += 0.1               // the mouse moves onto the strip (stay: onto the card)
        live.tick()
        out[mode.rawValue] = ["page": asidePage, "full_height": full.height, "height": strip.height, "away_from_browser": !tl.intersects(browser),
                              "hover": page, "alpha": spy.alphaValue]
        orderedOut += spy.orderedOut
    }
    out["opened"] = opened
    out["ordered_out"] = orderedOut
    // review round 2: hide is gone; it, or any other unknown value, is strip and is said once
    let env = ["GHOST_CARD_ASIDE": "hide"]
    out["hide_is"] = CardAside.mode(env).rawValue
    out["hide_says"] = CardAside.unknown(env) ?? ""
    return Output.line(out)
}

final class CardLive: NSObject, WKNavigationDelegate, WKScriptMessageHandler {
    let moment: Moment
    let raw: [String: Any]
    let spec: CardSpec
    var timeout: Double = 0
    var touchPath: String? = nil

    var panel: CardPanel!
    var web: WKWebView!
    var navigation = CardNavigation()
    var t0 = ProcessInfo.processInfo.systemUptime
    var shownAt = Output.iso(Date())
    var finished = false
    var lastMouse: CGPoint? = nil
    var lastTouchAt: Double = 0
    var lastMoveAt: Double = 0
    var onScreen = false
    var timer: Timer?
    var keys = KeyFocus()                          // lane 19b: who has the keyboard (the rule is in Core/Card.swift)
    var noteOpen = false                           // a note line in the page has the caret (the page says so: {type: "note"})
    var arrivedAt: Double? = nil                   // lane 22b: when the mouse moved onto the card (nil: off it, or resting where the card appeared)
    var saidMissed = false                         // lane 22b: the "key not taken" hint was shown (once per card)
    var lastSinceKey = Double.infinity             // lane 22b: seconds since the last key press anywhere, at the last tick
    // lane 22b: stepping aside when he opens a page from the card (the rule and the setting: CardAside in Core/Card.swift)
    var aside = CardAside.mode(ProcessInfo.processInfo.environment)
    var asideOn = false                            // shown as the strip
    var stripSize = CGSize(width: 720, height: 96) // the strip as the page measured it (without the margin)
    var browserAt: CGRect? = nil                   // the browser window, display points with a top-left origin; nil = not known
    var lastOpen: (target: URL, at: Double)? = nil // the page last opened from this card, and when (CardOpen.isRepeat)
    var openURL: (URL) -> Void = { _ = NSWorkspace.shared.open($0) }
    var browserRect: (URL) -> CGRect? = { CardLive.frontWindow(opening: $0) }
    lazy var screenRects: () -> (frame: CGRect, visible: CGRect) = { [unowned self] in (self.screen.frame, self.screen.visibleFrame) }
    // what the keyboard rule reads, and how the page is told: plain properties so the self-check can stand in for the mouse, the clock
    // and the last key press, and listen to what the page is told (cardFocusSelfcheck). The live window never changes them.
    var mouseLocation: () -> CGPoint = { NSEvent.mouseLocation }
    var clock: () -> Double = { ProcessInfo.processInfo.systemUptime }
    var secondsSinceKey: () -> Double = { CGEventSource.secondsSinceLastEventType(.combinedSessionState, eventType: .keyDown) }
    lazy var toPage: (String) -> Void = { [weak self] js in self?.web.evaluateJavaScript(js, completionHandler: nil) }
    var screen: NSScreen { NSScreen.screens.first ?? NSScreen.main! }

    init(moment: Moment, raw: [String: Any], spec: CardSpec) {
        self.moment = moment; self.raw = raw; self.spec = spec
    }

    /// Display points with a top-left origin (like Layout) -> Cocoa's bottom-left origin.
    func cocoa(_ r: CGRect) -> CGRect {
        let f = screenRects().frame
        return CGRect(x: f.minX + r.minX, y: f.maxY - r.maxY, width: r.width, height: r.height)
    }
    var visible: CGRect {
        let (f, v) = screenRects()
        return CGRect(x: v.minX - f.minX, y: f.maxY - v.maxY, width: v.width, height: v.height)
    }

    /// Lane 22b: the front window of the app that opens this URL (the browser for a page), in display points with a top-left origin, or
    /// nil. Read from the window list: bounds and owners need no permission (window names would, and are not read).
    static func frontWindow(opening url: URL) -> CGRect? {
        guard let app = NSWorkspace.shared.urlForApplication(toOpen: url),
              let pid = NSWorkspace.shared.runningApplications.first(where: { $0.bundleURL?.standardizedFileURL == app.standardizedFileURL })?.processIdentifier,
              let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] else { return nil }
        for w in list where (w[kCGWindowOwnerPID as String] as? Int32) == pid && (w[kCGWindowLayer as String] as? Int) == 0 {
            if let d = w[kCGWindowBounds as String] as? NSDictionary, let r = CGRect(dictionaryRepresentation: d as CFDictionary),
               r.width >= 200, r.height >= 200 {
                return r                                           // front to back: the first is the one in front
            }
        }
        return nil
    }

    /// Lane 22b: he opened a page from the card: the card gets out of its way (GHOST_CARD_ASIDE). Strip: the page draws the strip and
    /// sends its size, and handle("size") places it away from the browser window (looked up again a second later, when a browser
    /// that was not running has its window up). Stay: nothing moves. The card is never ordered out.
    func stepAside(from url: URL) {
        guard aside == .strip else { return }
        browserAt = browserRect(url)
        asideOn = true
        toPage("window.GHOST && window.GHOST.aside && window.GHOST.aside(true)")
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) { [weak self] in
            guard let self = self, self.asideOn, !self.finished else { return }
            self.browserAt = self.browserRect(url) ?? self.browserAt
            self.placeStrip()
        }
    }

    func placeStrip() {
        let f = cocoa(CardAside.stripFrame(visible: visible, browser: browserAt, width: stripSize.width, height: stripSize.height))
        if panel.frame != f { panel.setFrame(f, display: true) }
    }

    /// Back to the full card: the strip was hovered (the page is told; it sends its full size, and handle("size") docks it again).
    func comeBack() {
        guard asideOn else { return }
        asideOn = false
        toPage("window.GHOST && window.GHOST.aside && window.GHOST.aside(false)")
    }
    var displaySize: CGSize { screen.frame.size }

    static func configuration(queue: [String: Any], handler: WKScriptMessageHandler?) -> WKWebViewConfiguration {
        WebHome.ensure()
        let cfg = WKWebViewConfiguration()
        let q = (try? JSONSerialization.data(withJSONObject: queue)).flatMap { String(data: $0, encoding: .utf8) } ?? "{}"
        cfg.userContentController.addUserScript(WKUserScript(source: "window.GHOST_QUEUE = \(q);", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        if let h = handler { cfg.userContentController.add(h, name: "ghost") }
        return cfg
    }

    static func queueOf(_ raw: [String: Any]) -> [String: Any] {
        let q = raw["queue"] as? [String: Any] ?? [:]
        // items = the up-next list under a small card (ghost/window.py queue_items): passed through as given, the page escapes it
        return ["waiting": max(0, (q["waiting"] as? Int) ?? 0), "next": (q["next"] as? [Any]) ?? [], "items": (q["items"] as? [Any]) ?? []]
    }

    func run() {
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)                       // no Dock icon, never the front app
        if let say = CardAside.unknown(ProcessInfo.processInfo.environment) {   // lane 22b: said once, in the window's log (stderr)
            FileHandle.standardError.write(Data((say + "\n").utf8))
        }
        let frame = Card.frame(visible: visible, width: spec.width, height: 600)
        panel = CardPanel.make(cocoa(frame))
        panel.onClick = { [weak self] in self?.clicked() }
        web = CardWebView(frame: CGRect(origin: .zero, size: frame.size), configuration: CardLive.configuration(queue: CardLive.queueOf(raw), handler: self))
        web.setValue(false, forKey: "drawsBackground")
        web.navigationDelegate = self
        web.autoresizingMask = [.width, .height]
        panel.contentView = web
        web.loadHTMLString(spec.html, baseURL: URL(string: "file:///ghost-card/card.html"))
        ExitGuard.install()
        timer = Timer.scheduledTimer(withTimeInterval: 1.0 / 60, repeats: true) { [weak self] _ in self?.tick() }
        app.run()
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        // lane 19: not on screen yet. The page sends its final size once its fonts and pictures are ready, and the window appears then,
        // already that size (no flash of the wrong height). A page that never sends one is shown after a second anyway.
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) { [weak self] in self?.appear() }
    }

    /// On screen, at its final size: the page's arrival animation plays now. It does NOT take the keyboard here (lane 19b): only a
    /// mouse that moves on the card, or a click, does (tick, clicked).
    func appear() {
        guard !onScreen, !finished else { return }
        onScreen = true
        panel.orderFrontRegardless()
        t0 = ProcessInfo.processInfo.systemUptime
        shownAt = Output.iso(Date())
        lastMouse = mouseLocation()                                // where the mouse lies now is not a movement
        toPage("window.GHOST && window.GHOST.show()")
        touch()
    }

    /// Do what the keyboard rule said. Taking: the window first, then the page is told (it drops every key until it is). Giving back:
    /// the page stops listening first, then the window lets go.
    func keyboard(_ step: KeyFocus.Step) {
        switch step {
        case .take:
            panel.takeKeyboard()
            toPage("window.GHOST && window.GHOST.focus()")
        case .give:
            toPage("window.GHOST && window.GHOST.blur()")              // also takes the caret out of an open note line (lane 19c)
            noteOpen = false                                       // ...so the line no longer holds the keyboard: the next mouse leave gives it back
            panel.giveKeyboardBack()
        case .none:
            break
        }
    }

    /// A click on the card (CardPanel.sendEvent, before the page gets it).
    func clicked() {
        guard !finished else { return }
        keyboard(keys.click(onScreen: onScreen))
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(navigation.policy(navigationAction))
    }

    func userContentController(_ uc: WKUserContentController, didReceive message: WKScriptMessage) {
        // only the card page itself may answer, resize, touch or save: a script inside an option frame reaches the same bridge, so a
        // message from any other frame is dropped (lane 18 round 2: frames run their scripts now)
        guard message.frameInfo.isMainFrame, let m = message.body as? [String: Any] else { return }
        handle(m)
    }

    /// One message from the card page.
    func handle(_ m: [String: Any]) {
        guard let type = m["type"] as? String else { return }
        switch type {
        case "note":                                               // a note line got or lost the caret: the keyboard rule reads it on the next tick
            noteOpen = (m["open"] as? Bool) == true
        case "size":
            if let h = m["h"] as? Double ?? (m["h"] as? Int).map(Double.init) {
                if (m["aside"] as? Bool) == false { asideOn = false }      // lane 22b: a card key brought the strip back (the page says so)
                if asideOn {                                               // lane 22b: the strip, away from the browser window
                    let w = m["w"] as? Double ?? (m["w"] as? Int).map(Double.init) ?? Double(stripSize.width + 2 * Card.margin)
                    stripSize = CGSize(width: CGFloat(w) - 2 * Card.margin, height: CGFloat(h) - 2 * Card.margin)
                    placeStrip()
                } else {
                    let f = Card.frame(visible: visible, width: spec.width, height: CGFloat(h) - 2 * Card.margin)
                    if panel.frame != cocoa(f) { panel.setFrame(cocoa(f), display: true) }
                }
                appear()
            }
        case "touch":
            touch()
        case "draft":
            if let p = spec.draft { Card.saveDraft(m, to: p) }
        case "answer":
            finish(answer: m, timedOut: false)
        case "open":                                               // lane 20b: an option's own page in the default browser; not a pick
            if let u = m["url"] as? String, let url = CardOpen.target(u, allowed: CardOpen.allowed(raw)) {
                if !CardOpen.isRepeat(url, last: lastOpen, now: clock()) {
                    lastOpen = (url, clock())
                    openURL(url)
                }
                touch()
                stepAside(from: url)                               // lane 22b: and the card gets out of the page's way (a repeat too)
            }
        default:
            break
        }
    }

    func touch() {
        guard let p = touchPath else { return }
        if !FileManager.default.fileExists(atPath: p) { FileManager.default.createFile(atPath: p, contents: nil) }
        try? FileManager.default.setAttributes([.modificationDate: Date()], ofItemAtPath: p)
    }

    var cardOnScreen: CGRect {                                     // the card (not its margin), Cocoa coordinates
        panel.frame.insetBy(dx: Card.margin, dy: Card.margin)
    }

    func tick() {
        guard !finished else { return }
        let msOpen = (ProcessInfo.processInfo.systemUptime - t0) * 1000
        if timeout > 0 && msOpen >= timeout * 1000 { finish(answer: nil, timedOut: true); return }
        // clicks: only on the card; the margin (its shadow) lets them through
        let mouse = mouseLocation()
        let inside = cardOnScreen.contains(mouse)
        let moved = mouse != lastMouse
        if asideOn && inside && moved { comeBack() }               // lane 22b: hovering the strip brings the full card back
        if panel.ignoresMouseEvents == inside { panel.ignoresMouseEvents = !inside }
        // the mouse reaches the page from here, so signals and hover work whether or not the window has the keyboard. The page hears
        // where the mouse is BEFORE it hears about the keyboard: it answers a key only with the mouse on the card.
        if moved {
            lastMouse = mouse
            let f = panel.frame
            let x = mouse.x - f.minX, y = f.maxY - mouse.y
            toPage("window.GHOST && window.GHOST.mouse(\(x), \(y), \(inside))")
            if inside { touch(); lastTouchAt = clock(); lastMoveAt = clock() }
        } else if inside && clock() - lastTouchAt > 2 && clock() - lastMoveAt < 600 {   // a mouse left on it for 10 min is not him
            touch(); lastTouchAt = clock()                         // lane 20b: a mouse resting on the card is him reading it: the wait stays paused
        }
        // lane 22b: a key he pressed right after reaching for the card, that went to another app, is said on the card once (KeyFocus.missed)
        let since = secondsSinceKey()
        if !inside { arrivedAt = nil } else if onScreen && moved && arrivedAt == nil { arrivedAt = clock() }
        if onScreen && keys.missed(inside: inside, pressed: KeyFocus.pressed(since: since, last: lastSinceKey),
                                   arrivedAgo: arrivedAt.map { clock() - $0 }, said: saidMissed) {
            saidMissed = true
            toPage("window.GHOST && window.GHOST.missed && window.GHOST.missed()")
        }
        lastSinceKey = since
        // lane 19b: the keyboard is the card's only while the mouse is on it, and goes back when it leaves (the rule: KeyFocus)
        keyboard(keys.step(now: clock(), onScreen: onScreen, inside: inside, moved: moved, secondsSinceKey: since,
                           noteOpen: noteOpen, isKey: panel.isKeyWindow))
    }

    func finish(answer: [String: Any]?, timedOut: Bool) {
        guard !finished else { return }
        finished = true
        let msOpen = (ProcessInfo.processInfo.systemUptime - t0) * 1000
        let f = cardOnScreen, s = screen.frame
        let cardTL = CGRect(x: f.minX - s.minX, y: s.maxY - f.maxY, width: f.width, height: f.height)
        // lane 37c: the card always leaves now. Only a star still on its way (FeedbackStar) holds back the answer and the exit.
        var sent = false, gone = false
        FeedbackStar.close(answer, draft: spec.draft) { answer in
            print(Output.line(Card.output(pickId: self.moment.pickId, project: self.moment.project, answer: answer, shownAt: self.shownAt,
                                          display: s.size, card: cardTL, timedOut: timedOut, msOpen: msOpen, count: self.spec.count)))
            fflush(stdout)
            sent = true
            if gone { exit(0) }
        }
        toPage("window.GHOST && window.GHOST.leave()")
        DispatchQueue.main.asyncAfter(deadline: .now() + Card.leaveMs / 1000 + 0.02) {
            self.panel.orderOut(nil)
            gone = true
            if sent { exit(0) }
        }
    }
}

extension CardNavigation {
    mutating func policy(_ a: WKNavigationAction) -> WKNavigationActionPolicy {
        guard let frame = a.targetFrame else { return .cancel }      // no target frame = a new window
        return allows(mainFrame: frame.isMainFrame, other: a.navigationType == .other, url: a.request.url?.absoluteString ?? "") ? .allow : .cancel
    }
}

/// The offscreen card's only message: the unsent notes, saved exactly as the live window saves them (card-eval).
final class CardDraft: NSObject, WKScriptMessageHandler {
    let path: String
    init(path: String) { self.path = path }
    func userContentController(_ uc: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let m = message.body as? [String: Any], (m["type"] as? String) == "draft" else { return }
        Card.saveDraft(m, to: path)
    }
}

/// `ghost card-render`: the card drawn OFFSCREEN, on a plain desk the size of the screen, at the place the live window docks. No window is
/// ever ordered in.
final class CardRender: NSObject, WKNavigationDelegate {
    let spec: CardSpec
    let raw: [String: Any]
    let display: CGSize
    var theme = "dark"
    var at: Double? = nil
    var bgPath: String? = nil
    var crop = false
    var loaded = false
    var navigation = CardNavigation()

    init(spec: CardSpec, raw: [String: Any], display: CGSize) { self.spec = spec; self.raw = raw; self.display = display }

    func pump(until done: () -> Bool, timeout: TimeInterval) -> Bool {
        let end = Date().addingTimeInterval(timeout)
        while !done() && Date() < end { RunLoop.main.run(mode: .default, before: Date().addingTimeInterval(0.02)) }
        return done()
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { loaded = true }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(navigation.policy(navigationAction))
    }

    /// Test only (`ghost card-eval`): the card page loaded offscreen, under the live window's navigation rule. Runs `first`, waits,
    /// -> what `then` returns.
    func evaluate(first: String, then: String) throws -> String {
        NSApplication.shared.setActivationPolicy(.prohibited)
        let wv = WKWebView(frame: CGRect(x: 0, y: 0, width: spec.width, height: 700), configuration: CardLive.configuration(queue: CardLive.queueOf(raw), handler: spec.draft.map { CardDraft(path: $0) }))
        wv.navigationDelegate = self
        // lane 35: each option frame marks itself when its load event fires, so `first` waits for the frames, not for a fixed time
        wv.configuration.userContentController.addUserScript(WKUserScript(source: "addEventListener('load', e => { const t = e.target; if (t && t.tagName === 'IFRAME') t.setAttribute('data-ghost-loaded', ''); }, true);", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        wv.loadHTMLString(spec.html, baseURL: URL(string: "file:///ghost-card/card.html?still=1&live=1"))
        guard pump(until: { self.loaded }, timeout: 20) else { throw CardSpec.Bad(description: "the card page did not load") }
        _ = pump(until: { (self.eval(wv, "document.body.dataset.ready") as? String) == "1" }, timeout: 30)   // lane 35: a busy machine
        _ = pump(until: { (self.eval(wv, "[...document.querySelectorAll('iframe')].every(f => !f.hasAttribute('srcdoc') || f.hasAttribute('data-ghost-loaded'))") as? Bool) == true }, timeout: 20)
        _ = pump(until: { false }, timeout: 0.3)
        _ = eval(wv, first)
        _ = pump(until: { false }, timeout: 1.0)                       // time for a navigation or an onerror to happen
        guard let out = eval(wv, then, timeout: 60) as? String else { throw CardSpec.Bad(description: "the probe returned nothing") }
        return out
    }

    /// The answer of `js`; nil past `timeout` (lane 35: the test's own probe waits for its answer as long as a busy machine needs).
    func eval(_ wv: WKWebView, _ js: String, timeout: TimeInterval = 10) -> Any? {
        var out: Any? = nil, done = false
        wv.evaluateJavaScript(js) { r, _ in out = r; done = true }
        _ = pump(until: { done }, timeout: timeout)
        return out
    }

    /// -> the card's rectangle on the picture (top-left origin), printed on stderr so a test can read it.
    func render(to path: String) throws {
        NSApplication.shared.setActivationPolicy(.prohibited)
        let menu: CGFloat = 40                                       // a menu bar the height of his
        let visible = CGRect(x: 0, y: menu, width: display.width, height: display.height - menu)
        var frame = Card.frame(visible: visible, width: spec.width, height: 600)
        let wv = WKWebView(frame: CGRect(origin: .zero, size: frame.size), configuration: CardLive.configuration(queue: CardLive.queueOf(raw), handler: nil))
        wv.setValue(false, forKey: "drawsBackground")
        wv.navigationDelegate = self
        var q = "still=1&theme=\(theme)&avail=\(Int(display.height - menu))"
        if let a = at { q += "&at=\(a)" }
        wv.loadHTMLString(spec.html, baseURL: URL(string: "file:///ghost-card/card.html?\(q)"))
        guard pump(until: { self.loaded }, timeout: 20) else { throw CardSpec.Bad(description: "the card page did not load") }
        guard pump(until: { (self.eval(wv, "document.body.dataset.ready") as? String) == "1" }, timeout: 20) else {
            throw CardSpec.Bad(description: "the card page never said it was ready")
        }
        guard let h = (eval(wv, "window.GHOST.size().h") as? NSNumber)?.doubleValue else { throw CardSpec.Bad(description: "the card page gave no size") }
        frame = Card.frame(visible: visible, width: spec.width, height: CGFloat(h))
        wv.frame = CGRect(origin: .zero, size: frame.size)
        _ = pump(until: { false }, timeout: 0.6)                        // layout, fonts, the dotted ghost
        if let a = at { _ = eval(wv, "window.GHOST.paint(\(a))") }
        _ = pump(until: { false }, timeout: 0.1)
        var img: NSImage? = nil, done = false
        let cfg = WKSnapshotConfiguration()
        cfg.rect = wv.bounds
        cfg.snapshotWidth = NSNumber(value: Double(frame.width) * 2)
        wv.takeSnapshot(with: cfg) { i, _ in img = i; done = true }
        guard pump(until: { done }, timeout: 15), let snap = img else { throw CardSpec.Bad(description: "the card snapshot failed") }

        let canvas = crop ? frame.insetBy(dx: -Card.margin, dy: -Card.margin).intersection(CGRect(origin: .zero, size: display)) : CGRect(origin: .zero, size: display)
        let scale: CGFloat = 2
        let W = Int(canvas.width * scale), H = Int(canvas.height * scale)
        guard let ctx = CGContext(data: nil, width: W, height: H, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { throw CardSpec.Bad(description: "cannot make bitmap") }
        let gc = NSGraphicsContext(cgContext: ctx, flipped: true)
        ctx.translateBy(x: 0, y: CGFloat(H)); ctx.scaleBy(x: scale, y: -scale)
        ctx.translateBy(x: -canvas.minX, y: -canvas.minY)
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = gc
        let all = CGRect(origin: .zero, size: display)
        if let p = bgPath, let bg = NSImage(contentsOfFile: p) {
            bg.draw(in: all, from: .zero, operation: .copy, fraction: 1, respectFlipped: true, hints: nil)
        } else {                                                     // a quiet stand-in desk: his two halves, a menu bar
            (theme == "light" ? NSColor(white: 0.91, alpha: 1) : NSColor(calibratedRed: 0.10, green: 0.10, blue: 0.11, alpha: 1)).setFill()
            all.fill()
            (theme == "light" ? NSColor(white: 0.94, alpha: 1) : NSColor(calibratedRed: 0.08, green: 0.08, blue: 0.09, alpha: 1)).setFill()
            CGRect(x: 0, y: 0, width: display.width, height: menu).fill()
            (theme == "light" ? NSColor(white: 0.85, alpha: 1) : NSColor(white: 0.16, alpha: 1)).setFill()
            CGRect(x: display.width / 2, y: menu, width: 1, height: display.height - menu).fill()
        }
        snap.draw(in: frame, from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
        NSGraphicsContext.restoreGraphicsState()
        guard let cg = ctx.makeImage(), let png = NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:]) else {
            throw CardSpec.Bad(description: "cannot encode png")
        }
        try png.write(to: URL(fileURLWithPath: path))
        let c = Card.cardRect(window: frame)
        FileHandle.standardError.write(Data("card \(Int(c.minX)) \(Int(c.minY)) \(Int(c.width)) \(Int(c.height))\n".utf8))
    }
}


/// Lane 20b: what the card's Open control may open. Only a target the card itself was built with (an option's file or URL, a loop-back's
/// before or after), and only an http(s) address or an existing local file: a page inside an option frame can never make it open anything.
enum CardOpen {
    static func allowed(_ raw: [String: Any]) -> [String] {
        let card = raw["card"] as? [String: Any] ?? [:]
        var out: [String] = ((card["choices"] as? [[String: Any]]) ?? []).compactMap { $0["open"] as? String }
        if let o = (card["details"] as? [String: Any])?["open"] as? [String: Any] {
            out += ["after", "before"].compactMap { o[$0] as? String }
        }
        return out
    }

    static func target(_ s: String, allowed: [String]) -> URL? {
        guard allowed.contains(s) else { return nil }
        let low = s.lowercased()
        if low.hasPrefix("http://") || low.hasPrefix("https://") { return URL(string: s) }
        guard s.hasPrefix("/"), FileManager.default.fileExists(atPath: s) else { return nil }
        return URL(fileURLWithPath: s)
    }

    /// The same page asked for again this soon after it was opened is one ask (a second press of O, a double click, a click then the
    /// key): nothing new is opened. Later, or for another page, it opens.
    static let again = 1.0
    static func isRepeat(_ url: URL, last: (target: URL, at: Double)?, now: Double) -> Bool {
        guard let l = last, l.target.standardized == url.standardized else { return false }
        return now >= l.at && now - l.at < again
    }

    /// Test only (`ghost card-open-selfcheck`): the rule above, with no window and nothing opened.
    static func selfcheck() -> String {
        let raw: [String: Any] = ["card": ["choices": [["label": "a", "open": "/bin/sh"], ["label": "b", "open": "http://localhost:3000/x"]],
                                           "details": ["open": ["after": "https://example.test/after"]]]]
        let a = allowed(raw)
        let ok = target("/bin/sh", allowed: a) != nil && target("http://localhost:3000/x", allowed: a) != nil
            && target("https://example.test/after", allowed: a) != nil && target("/etc/hosts", allowed: a) == nil
            && target("file:///bin/sh", allowed: a + ["file:///bin/sh"]) == nil && target("/nope/missing.html", allowed: ["/nope/missing.html"]) == nil
            && target("javascript:alert(1)", allowed: ["javascript:alert(1)"]) == nil
        return ok ? "open ok" : "open FAILED"
    }
}
