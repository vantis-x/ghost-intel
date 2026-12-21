import AppKit
import WebKit
import Carbon.HIToolbox

/// A window that can never become the key window: typing keeps going to the app the user is in.
final class GhostPanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}

func makePanel(_ frame: CGRect) -> GhostPanel {
    let p = GhostPanel(contentRect: frame, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    p.isOpaque = false
    p.backgroundColor = .clear
    p.hasShadow = false
    p.level = .screenSaver                       // above full-screen apps
    p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
    p.hidesOnDeactivate = false
    p.isReleasedWhenClosed = false
    p.becomesKeyOnlyIfNeeded = true
    return p
}

/// Shows the cards on the primary display, takes one click (and, with `--note`, one optional note), prints one
/// JSON line, exits.
/// One small window per card (and one for None), so the gaps between them are not windows at all:
/// the user's work stays visible AND clickable around the cards.
///
/// Feel (see Motion.swift for every number): the strip, then the cards, fade in and rise 8 pt, once. Hover goes
/// solid, brightens the border and lifts 1.01. Nothing loops or idles. Only opacity and transform move (plus the
/// card border colour). Under Reduce Motion everything is a plain fade.
final class Live: NSObject, WKNavigationDelegate, NSTextViewDelegate {
    let moment: Moment
    let opacity: Float
    let screen: NSScreen
    let display: CGSize
    let cards: [CGRect]
    let noneRect: CGRect
    let bannerRect: CGRect
    let tracker: Tracker
    let reduce = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
    var panels: [GhostPanel] = []
    var roots: [FlippedView] = []          // each card window's root: opacity and transform are animated here
    var lines: [HairlineView] = []
    var bannerPanel: GhostPanel!
    var bannerRoot: FlippedView!
    var nonePanel: GhostPanel!
    var noneView: ChromeView!
    var webViews: [WKWebView] = []
    var loaded = 0
    var began = false
    var started = false                    // the pick clock is running (entrance finished)
    var t0: TimeInterval = 0
    var shownAt = Date()
    var hovered = -2
    var finished = false
    var timer: Timer?
    let hotKey = EscapeHotKey()
    var timeout: Double = 0            // seconds; 0 = wait for the pick however long it takes
    var noneHot = false
    // ---- the note (`--note` only; with it off none of these is ever used) ----
    var noteMode = false
    let tabKey = EscapeHotKey(keyCode: UInt32(kVK_Tab))
    var addButtons: [ChromeView] = []
    var flow = NoteFlow()                  // which card's line is open, and what each event does to it
    var noteCard: Int? { flow.card }
    var parkedMouse: CGPoint? = nil        // where the mouse was when the keyboard left the line
    var chosenMs = 0.0                     // ms_to_pick: when that card was chosen
    var notePanel: NotePanel?
    var noteBox: NoteBox?
    var hintPanel: GhostPanel?             // the always-on "TAB  ADD A NOTE TO YOUR PICK"
    var hintView: ChromeView?
    // ---- a refine round (moment.doneLabel set): "This is it" beside None, and the earlier picks ----
    var donePanel: GhostPanel?
    var doneView: ChromeView?
    var doneHot = false
    var historyPanel: GhostPanel?
    var historyView: ChromeView?
    var doneRect: CGRect { moment.doneLabel == nil ? .zero : Layout.doneControl(display: display, cards: cards) }
    // ---- the one queue: "Decide later", and the touch file that tells the queue the person is still here ----
    var laterPanel: GhostPanel?
    var laterView: ChromeView?
    var laterHot = false
    var laterRect: CGRect { moment.canLater ? Layout.laterControl(display: display, cards: cards, done: moment.doneLabel != nil) : .zero }
    var touchPath: String? = nil
    var presence = Presence()
    var presenceTimer: Timer?
    /// Its own timer, separate from the hover tick (which stops while the note field is open): mouse movement, a key press or an
    /// open note field = the person is here (rules in Core/Presence.swift). The file's time is set at most once a second.
    func startPresence() {
        guard touchPath != nil else { return }
        presenceTimer = Timer.scheduledTimer(withTimeInterval: 0.25, repeats: true) { [weak self] _ in self?.presenceTick() }
        RunLoop.main.add(presenceTimer!, forMode: .common)
    }
    func presenceTick() {
        guard !finished, let path = touchPath else { return }
        if presence.step(now: ProcessInfo.processInfo.systemUptime, mouse: mouseInDisplay(), noteOpen: noteCard != nil) {
            if utimes(path, nil) != 0 { FileManager.default.createFile(atPath: path, contents: nil) }
        }
    }

    init(moment: Moment, opacity: CGFloat) {
        self.moment = moment
        self.opacity = Float(opacity)
        screen = NSScreen.screens.first ?? NSScreen.main!       // primary display (the one with the menu bar)
        display = screen.frame.size
        cards = Layout.cards(display: display, count: moment.options.count,
                             safeTop: screen.frame.maxY - screen.visibleFrame.maxY)
        bannerRect = Layout.banner(cards: cards)
        noneRect = Layout.noneControl(display: display, cards: cards)
        tracker = Tracker(cards: cards)
        super.init()
    }

    /// top-left display coordinates -> Cocoa window frame
    func cocoaFrame(_ r: CGRect) -> CGRect {
        CGRect(x: screen.frame.minX + r.minX, y: screen.frame.maxY - r.maxY, width: r.width, height: r.height)
    }

    // ---- animation helpers: explicit Core Animation, played once, model value set to the end state ----
    static let easeOut = CAMediaTimingFunction(controlPoints: 0.22, 1, 0.36, 1)      // ease-out, no overshoot, never a bounce

    func current(_ l: CALayer, _ key: String) -> Any? { (l.presentation() ?? l).value(forKeyPath: key) }

    func play(_ l: CALayer, _ key: String, from: Any? = nil, to: Any, dur: Double, delay: Double = 0) {
        let a = CABasicAnimation(keyPath: key)
        a.fromValue = from ?? current(l, key)
        a.toValue = to
        a.duration = dur
        a.beginTime = CACurrentMediaTime() + delay
        a.fillMode = .backwards                 // holds the start state during the stagger delay
        a.timingFunction = Live.easeOut
        l.setValue(to, forKeyPath: key)
        l.add(a, forKey: key)
    }

    /// scale about the window's centre, then shift down by `dy` (positive = lower on screen). Wrapped for Core Animation.
    func xform(scale: CGFloat, dy: CGFloat, size: CGSize) -> NSValue {
        var t = CATransform3DMakeTranslation(size.width / 2, size.height / 2 + dy, 0)
        t = CATransform3DScale(t, scale, scale, 1)
        return NSValue(caTransform3D: CATransform3DTranslate(t, -size.width / 2, -size.height / 2, 0))
    }

    func run() {
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)                      // no Dock icon, never becomes the front app
        let tabH = Layout.tabSize.height, pad = Layout.pad
        let bs = screen.backingScaleFactor
        for (i, r) in cards.enumerated() {
            let win = Layout.window(for: r)
            let panel = makePanel(cocoaFrame(win))
            let root = FlippedView(frame: CGRect(origin: .zero, size: win.size))
            root.wantsLayer = true
            let content = FlippedView(frame: CGRect(x: pad, y: pad + tabH, width: r.width, height: r.height))
            content.wantsLayer = true
            content.layer?.cornerRadius = Chrome.radius
            content.layer?.masksToBounds = true
            let wv = WKWebView(frame: content.bounds, configuration: Page.configuration())
            wv.pageZoom = r.width / Layout.viewportW
            wv.navigationDelegate = self
            wv.autoresizingMask = [.width, .height]
            Page.hideNativeScrollers(wv)
            wv.loadHTMLString(moment.options[i], baseURL: nil)
            content.addSubview(wv)
            let hit = ChromeView(frame: content.bounds, kind: .hit)    // on top of the page: it catches the click
            hit.autoresizingMask = [.width, .height]
            hit.onClick = { [weak self] in self?.pick(i) }
            content.addSubview(hit)
            root.addSubview(content)
            // border: a real layer border exactly one device pixel wide, drawn above the page
            let line = HairlineView(frame: content.frame, pixel: 1 / bs)
            root.addSubview(line)
            lines.append(line)
            let tab = ChromeView(frame: CGRect(x: pad, y: pad, width: Layout.tabSize.width, height: tabH), kind: .badge(i + 1))
            tab.onClick = { [weak self] in self?.pick(i) }
            root.addSubview(tab)
            if noteMode {
                let add = ChromeView(frame: Layout.addNotePill(for: content.frame), kind: .addNote)
                add.onClick = { [weak self] in self?.openNote(i) }
                add.isHidden = true                              // shown on the hovered card only
                root.addSubview(add)
                addButtons.append(add)
            }
            webViews.append(wv)
            panel.contentView = root
            root.layer?.opacity = 0                              // invisible until its turn in the entrance
            panels.append(panel)
            roots.append(root)
        }
        bannerPanel = makePanel(cocoaFrame(Layout.bannerWindow(for: bannerRect)))
        bannerPanel.ignoresMouseEvents = true                    // the strip never blocks the user's work
        bannerRoot = FlippedView(frame: CGRect(origin: .zero, size: bannerPanel.frame.size))
        bannerRoot.wantsLayer = true
        bannerRoot.addSubview(ChromeView(frame: CGRect(x: pad, y: pad, width: bannerRect.width, height: bannerRect.height),
                                         kind: .banner(moment)))
        bannerRoot.layer?.opacity = 0
        bannerPanel.contentView = bannerRoot
        nonePanel = makePanel(cocoaFrame(noneRect))
        noneView = ChromeView(frame: CGRect(origin: .zero, size: noneRect.size), kind: moment.noneLabel.map { .noneLabeled($0) } ?? .none)
        noneView.wantsLayer = true
        noneView.onClick = { [weak self] in self?.pick(nil) }
        nonePanel.contentView = noneView
        noneView.layer?.opacity = 0
        if let label = moment.doneLabel {
            let panel = makePanel(cocoaFrame(doneRect))
            let view = ChromeView(frame: CGRect(origin: .zero, size: doneRect.size), kind: .done(label))
            view.wantsLayer = true
            view.onClick = { [weak self] in self?.pickDone() }
            panel.contentView = view
            view.layer?.opacity = 0
            donePanel = panel
            doneView = view
        }
        if moment.canLater {
            let panel = makePanel(cocoaFrame(laterRect))
            let view = ChromeView(frame: CGRect(origin: .zero, size: laterRect.size), kind: .noneLabeled("DECIDE LATER"))
            view.wantsLayer = true
            view.onClick = { [weak self] in self?.pickLater() }
            panel.contentView = view
            view.layer?.opacity = 0
            laterPanel = panel
            laterView = view
        }
        let hr = Layout.historyStrip(display: display, cards: cards, done: moment.doneLabel != nil, later: moment.canLater)
        if !moment.history.isEmpty && hr != .zero {
            let panel = makePanel(cocoaFrame(hr))
            panel.ignoresMouseEvents = true
            let view = ChromeView(frame: CGRect(origin: .zero, size: hr.size), kind: .history(moment.history))
            view.wantsLayer = true
            panel.contentView = view
            view.layer?.opacity = 0
            historyPanel = panel
            historyView = view
        }
        if noteMode {                            // the hint: same row as None, never moves, never takes a click
            let r = Layout.alwaysHint(display: display, cards: cards, later: laterRect)
            let panel = makePanel(cocoaFrame(r))
            panel.ignoresMouseEvents = true
            let view = ChromeView(frame: CGRect(origin: .zero, size: r.size), kind: .alwaysHint)
            view.wantsLayer = true
            panel.contentView = view
            view.layer?.opacity = 0
            hintPanel = panel
            hintView = view
        }

        // Esc = none, with no keyboard focus and no permission. Held only while the cards are up, released on every exit.
        hotKey.onPress = { [weak self] in self?.pick(nil) }
        holdEsc(true)
        // Tab = note on the hovered card. Registered only while one is hovered (see syncKeys).
        tabKey.onPress = { [weak self] in
            guard let self = self, self.hovered >= 0 else { return }
            self.openNote(self.hovered)
        }
        ExitGuard.install(hotKey, tabKey)
        if timeout > 0 {
            DispatchQueue.main.asyncAfter(deadline: .now() + timeout) { [weak self] in
                guard let self = self, !self.finished else { return }
                // also with the note line open: nothing was sent with Return, so it is a timeout, not a pick
                if self.started { self.pick(nil, timedOut: true) }
                else { self.hotKey.release(); FileHandle.standardError.write(Data("ghost: timed out before the cards were ready\n".utf8)); exit(3) }
            }
        }
        startPresence()
        DispatchQueue.main.asyncAfter(deadline: .now() + 3) { [weak self] in self?.begin() }   // a page that never reports "loaded"
        app.run()
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        loaded += 1
        Page.hideNativeScrollers(webView)         // WebKit may add its scroll view only once the page is up
        if loaded >= webViews.count { DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { [weak self] in self?.begin() } }
    }
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(navigationAction.navigationType == .other ? .allow : .cancel)   // an option is a picture, not a browser
    }

    /// The entrance: strip, then the cards (40 ms apart), then None. Plays once. The pick clock starts only when
    /// the last piece is fully in, so the entrance never counts as time the user took to choose.
    func begin() {
        if began { return }
        began = true
        for p in panels { p.orderFrontRegardless() }
        bannerPanel.orderFrontRegardless()
        nonePanel.orderFrontRegardless()
        hintPanel?.orderFrontRegardless()
        donePanel?.orderFrontRegardless()
        laterPanel?.orderFrontRegardless()
        historyPanel?.orderFrontRegardless()
        let m = Motion.entrance(cards: cards.count, reduceMotion: reduce)
        let still = NSValue(caTransform3D: CATransform3DIdentity)
        func rise(_ l: CALayer, _ size: CGSize, _ step: Motion.Step, to opacityEnd: Float) {
            play(l, "opacity", from: 0, to: opacityEnd, dur: step.duration, delay: step.delay)
            if step.rise > 0 {
                play(l, "transform", from: xform(scale: 1, dy: step.rise, size: size), to: still, dur: step.duration, delay: step.delay)
            }
        }
        rise(bannerRoot.layer!, bannerRoot.bounds.size, m.strip, to: 1)
        for (i, root) in roots.enumerated() { rise(root.layer!, root.bounds.size, m.cards[i], to: opacity) }
        play(noneView.layer!, "opacity", from: 0, to: 1, dur: m.none.duration, delay: m.none.delay)
        if let l = hintView?.layer { play(l, "opacity", from: 0, to: Float(1), dur: m.none.duration, delay: m.none.delay) }
        for v in [doneView, historyView, laterView] { if let l = v?.layer { play(l, "opacity", from: 0, to: Float(1), dur: m.none.duration, delay: m.none.delay) } }
        DispatchQueue.main.asyncAfter(deadline: .now() + Motion.entranceTotal(cards: cards.count)) { [weak self] in self?.startClock() }
    }

    func startClock() {
        if started || finished { return }
        started = true
        t0 = ProcessInfo.processInfo.systemUptime
        shownAt = Date()
        runTimer()
    }

    func runTimer() {
        hovered = -2
        timer = Timer.scheduledTimer(withTimeInterval: 1.0 / 60.0, repeats: true) { [weak self] _ in self?.tick() }
        RunLoop.main.add(timer!, forMode: .common)
    }

    /// Mouse position without any permission: NSEvent.mouseLocation works for any app.
    func mouseInDisplay() -> CGPoint {
        let m = NSEvent.mouseLocation
        return CGPoint(x: m.x - screen.frame.minX, y: screen.frame.maxY - m.y)
    }
    func nowMs() -> Double { (ProcessInfo.processInfo.systemUptime - t0) * 1000 }

    func tick() {
        if finished { return }
        let p = mouseInDisplay()
        tracker.sample(t: nowMs(), x: p.x, y: p.y)
        let hs = Hover.state(at: p, cards: cards, none: noneRect, done: doneRect, later: laterRect)
        if hs.later != laterHot { laterHot = hs.later; laterView?.hot = hs.later }
        if hs.card != hovered { setHover(hs.card) }
        if hs.none != noneHot { noneHot = hs.none; noneView.hot = hs.none }
        if hs.done != doneHot { doneHot = hs.done; doneView?.hot = hs.done }
        if noteMode {
            for (i, b) in addButtons.enumerated() {          // the pill brightens under the mouse
                let on = i == hs.card && Layout.addNotePill(for: cards[i]).contains(p)
                if b.hot != on { b.hot = on }
            }
            syncKeys()
        }
    }

    func holdEsc(_ want: Bool) {
        if !hotKey.hold(want) { FileHandle.standardError.write(Data("ghost: Esc could not be registered; use None of these\n".utf8)) }
    }

    /// Holds exactly the hot keys Note.keys allows right now.
    func syncKeys() {
        // after the user left the line for another app, Tab stays the user's until the mouse moves again
        if let p = parkedMouse, p != mouseInDisplay() { parkedMouse = nil }
        let want = Note.keys(noteMode: noteMode, noteOpen: noteCard != nil, hovered: hovered,
                             mouseMoved: tracker.firstMoveMs != nil && parkedMouse == nil, finished: finished)
        holdEsc(want.esc)
        if !tabKey.hold(want.tab) {
            FileHandle.standardError.write(Data("ghost: Tab could not be registered; use Add a note\n".utf8))
        }
    }

    /// Hover: solid, border grey -> off-white, 1.01 lift, 120 ms. Leaving reverses it from wherever it is.
    func setHover(_ h: Int) {
        hovered = h
        for (i, root) in roots.enumerated() {
            let on = (i == h)
            let l = root.layer!
            play(l, "opacity", to: on ? Float(1) : opacity, dur: Motion.hoverDur)
            play(l, "transform", to: xform(scale: on ? Motion.hoverScale(reduceMotion: reduce) : 1, dy: 0, size: root.bounds.size), dur: Motion.hoverDur)
            lines[i].setBorder(on ? Palette.cardBorderHot : Palette.cardBorder, animated: true, dur: Motion.hoverDur, ease: Live.easeOut)
        }
        for (i, b) in addButtons.enumerated() { b.isHidden = i != h }
        // the page itself: a card framed on what differs eases out to the full page after the mouse rests on it (ghost/focus.py)
        for (i, wv) in webViews.enumerated() {
            wv.evaluateJavaScript("window.__ghostHover && window.__ghostHover(\(i == h))", completionHandler: nil)
        }
    }

    // ---- the note ----

    /// Chooses card `i` and opens its note field. The pick clock stops here; Return sends, Esc comes back.
    func openNote(_ i: Int) {
        if finished || !started || noteCard != nil { return }
        let p = mouseInDisplay()
        chosenMs = nowMs()
        tracker.finish(t: chosenMs, x: p.x, y: p.y)
        let draft = flow.open(i)
        timer?.invalidate()
        syncKeys()                               // Esc and Tab are let go BEFORE the field takes the keyboard

        for b in addButtons { b.isHidden = true }
        for (j, root) in roots.enumerated() {
            let l = root.layer!
            play(l, "opacity", to: j == i ? Float(1) : Motion.noteDim, dur: Motion.hoverDur)
            play(l, "transform", to: xform(scale: 1, dy: 0, size: root.bounds.size), dur: Motion.hoverDur)
            lines[j].setBorder(j == i ? Palette.cardBorderPick : Palette.cardBorder, animated: true, dur: Motion.hoverDur, ease: Live.easeOut)
        }
        noneHot = false
        noneView.hot = false
        nonePanel.orderOut(nil)                  // put away while the user types; Esc brings the cards and None back
        donePanel?.orderOut(nil)
        laterPanel?.orderOut(nil)
        hintPanel?.orderOut(nil)                 // the field says its own keys

        let line = Layout.noteLine(for: cards[i])
        let panel = NotePanel(contentRect: cocoaFrame(line.insetBy(dx: -Layout.pad, dy: -Layout.pad)))
        let root = FlippedView(frame: CGRect(origin: .zero, size: panel.frame.size))
        let box = NoteBox(width: line.width, draft: draft)
        box.setFrameOrigin(CGPoint(x: Layout.pad, y: Layout.pad))
        box.wantsLayer = true
        box.text.delegate = self
        let view = box.text

        panel.onLostKeyboard = { [weak self, weak panel] in
            guard let self = self, let panel = panel, self.notePanel === panel else { return }
            self.leaveNote()
        }
        root.addSubview(box)
        panel.contentView = root
        notePanel = panel
        noteBox = box
        fitNote()                                // words put back may already need more than one line

        let step = Motion.noteEntrance(reduceMotion: reduce)       // once: a short fade and a small rise
        play(box.layer!, "opacity", from: 0, to: Float(1), dur: step.duration)
        if step.rise > 0 {
            let at = box.layer!.transform
            play(box.layer!, "transform", from: NSValue(caTransform3D: CATransform3DTranslate(at, 0, step.rise, 0)),
                 to: NSValue(caTransform3D: at), dur: step.duration)
        }
        panel.makeKeyAndOrderFront(nil)          // takes the keyboard without making ghost the front app
        panel.makeFirstResponder(view)
        view.setSelectedRange(NSRange(location: view.string.utf16.count, length: 0))     // put-back words are not selected
        view.scrollRangeToVisible(view.selectedRange())
    }

    /// Grows or shrinks the field's window to fit its words.
    func fitNote() {
        guard let i = noteCard, let panel = notePanel, let box = noteBox else { return }
        let line = Layout.noteLine(for: cards[i], lines: box.fit())
        let frame = cocoaFrame(line.insetBy(dx: -Layout.pad, dy: -Layout.pad))
        if frame != panel.frame {
            panel.setFrame(frame, display: true)
            panel.contentView?.frame = CGRect(origin: .zero, size: frame.size)
        }
    }

    func textDidChange(_ notification: Notification) { presence.key(); fitNote() }

    private func dropNoteLine() {
        notePanel?.orderOut(nil)                 // the keyboard goes back to the app the user is in
        notePanel = nil
        noteBox = nil
    }

    /// Esc in the field: back to the cards, the words are dropped.
    func closeNote() {
        if finished || noteCard == nil { return }
        flow.escape()
        backToCards()
    }

    /// The user clicked into another app: the same way back, so None and Esc work. The words wait for that card.
    func leaveNote() {
        if finished || noteCard == nil { return }
        flow.lostKeyboard(typed: noteBox?.text.string ?? "")
        parkedMouse = mouseInDisplay()
        backToCards()
    }

    /// The time spent in the line is not hover time.
    private func backToCards() {
        dropNoteLine()
        tracker.resume(t: nowMs())
        nonePanel.orderFrontRegardless()
        hintPanel?.orderFrontRegardless()
        donePanel?.orderFrontRegardless()
        laterPanel?.orderFrontRegardless()
        runTimer()                               // the next tick re-applies hover to every card
        setHover(-1)
        hovered = -2
        syncKeys()                               // Esc is None again
    }

    /// Return: the pick goes out, with the words if there are any. Nothing else sends a note.
    func send(note: String?) {
        guard let i = noteCard else { return }
        answer(i, ms: chosenMs, note: note, msToNote: nowMs() - chosenMs)
    }

    /// Return sends, Shift+Return is a line break, Esc goes back. The rules are in `Note.key`.
    func textView(_ textView: NSTextView, doCommandBy sel: Selector) -> Bool {
        presence.key()                           // arrows, delete, Return: a key is a key
        let shift = NSApp.currentEvent?.modifierFlags.contains(.shift) ?? false
        switch Note.key(command: NSStringFromSelector(sel), shift: shift) {
        case .send: send(note: textView.string)
        case .lineBreak: textView.insertText("\n", replacementRange: textView.selectedRange())
        case .cancel: closeNote()
        case .swallow: break
        case .pass: return false
        }
        return true
    }

    func pick(_ i: Int?, timedOut: Bool = false) {
        if finished || !started { return }       // a click while the cards are still arriving is not a pick
        if noteCard != nil {
            if flow.click(i) == .ignore { return }   // the chosen card: a double click on Add a note must not send
            tracker.resume(t: nowMs())           // another card clicked: a plain pick of that one, the words are dropped
        }
        let p = mouseInDisplay()
        let ms = nowMs()
        tracker.finish(t: ms, x: p.x, y: p.y)
        answer(i, ms: ms, timedOut: timedOut)
    }

    /// "This is it": no change wanted. Not a card and not None: the answer carries done = true.
    func pickDone() {
        if finished || !started || noteCard != nil { return }
        let p = mouseInDisplay()
        let ms = nowMs()
        tracker.finish(t: ms, x: p.x, y: p.y)
        answer(nil, ms: ms, done: true)
    }

    /// "Decide later": no answer now. The agent goes on with its guess; this ask comes back after the ones agents wait on.
    func pickLater() {
        if finished || !started || noteCard != nil { return }
        let p = mouseInDisplay()
        let ms = nowMs()
        tracker.finish(t: ms, x: p.x, y: p.y)
        answer(nil, ms: ms, later: true)
    }

    /// The one way out: print the line, fade, exit.
    func answer(_ i: Int?, ms: Double, timedOut: Bool = false, note: String? = nil, msToNote: Double = 0, done: Bool = false, later: Bool = false) {
        if finished { return }
        finished = true
        hotKey.release()                         // Esc and Tab go back to the user's app the moment the answer is in
        tabKey.release()
        timer?.invalidate()
        for b in addButtons { b.isHidden = true }
        notePanel?.orderOut(nil)                 // the line goes at once, so the keyboard is back in the user's app right away
        let out = Output.build(moment: moment, chosen: i, msToPick: ms, shownAt: Output.iso(shownAt), tracker: tracker, display: display,
                               timedOut: timedOut, note: note, msToNote: msToNote,
                               noteOpens: noteMode ? flow.opens : 0, noteCancels: noteMode ? flow.cancels : 0, done: done, later: later)
        // The answer goes out NOW and stdout is closed, so whoever is reading gets it and EOF at once.
        // The process then lives ~300 ms only to finish the fade, and its windows stop taking clicks.
        print(Output.line(out))
        fflush(stdout)
        fclose(stdout)
        for p in panels { p.ignoresMouseEvents = true }
        nonePanel.ignoresMouseEvents = true
        donePanel?.ignoresMouseEvents = true
        laterPanel?.ignoresMouseEvents = true
        var all: [CALayer] = roots.map { $0.layer! } + [bannerRoot.layer!, noneView.layer!]
        if let l = hintView?.layer { all.append(l) }
        for v in [doneView, historyView, laterView] { if let l = v?.layer { all.append(l) } }
        if let pickedIndex = i {
            for (j, l) in all.enumerated() where j != pickedIndex {
                play(l, "opacity", to: Float(0), dur: Motion.othersFade)
            }
            lines[pickedIndex].setBorder(Palette.cardBorderPick, animated: true, dur: 0.06, ease: Live.easeOut)
            let l = roots[pickedIndex].layer!
            play(l, "opacity", to: Float(1), dur: 0.06)
            DispatchQueue.main.asyncAfter(deadline: .now() + Motion.pickHold) {
                self.play(l, "opacity", to: Float(0), dur: Motion.pickFade)
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + Motion.pickExitTotal + 0.03) { exit(0) }
        } else {
            for l in all { play(l, "opacity", to: Float(0), dur: Motion.noneFade) }
            DispatchQueue.main.asyncAfter(deadline: .now() + Motion.noneFade + 0.03) { exit(0) }
        }
    }
}

/// The one window that may take the keyboard, and only while the note field is open. Non-activating: the app the user is
/// in stays the front app, as with a search bar that floats over it.
final class NotePanel: NSPanel {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
    var onLostKeyboard: (() -> Void)?

    /// Looked at again one turn later: only a keyboard that is really gone counts.
    override func resignKey() {
        super.resignKey()
        DispatchQueue.main.async { [weak self] in
            guard let self = self, !self.isKeyWindow else { return }
            self.onLostKeyboard?()
        }
    }

    init(contentRect: CGRect) {
        super.init(contentRect: contentRect, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        isOpaque = false
        backgroundColor = .clear
        hasShadow = false
        level = NSWindow.Level(rawValue: NSWindow.Level.screenSaver.rawValue + 1)    // above the cards
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        hidesOnDeactivate = false
        isReleasedWhenClosed = false
    }

    /// There is no Edit menu in this process, so copy, paste and friends are wired here.
    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if event.modifierFlags.intersection([.command, .option, .control]) == .command {
            let actions: [String: Selector] = ["v": #selector(NSText.paste(_:)), "c": #selector(NSText.copy(_:)),
                                               "x": #selector(NSText.cut(_:)), "a": #selector(NSText.selectAll(_:))]
            if let a = actions[event.charactersIgnoringModifiers ?? ""], firstResponder?.tryToPerform(a, with: self) == true { return true }
        }
        return super.performKeyEquivalent(with: event)
    }
}

/// The card border: a layer border one device pixel wide (crisp on a 1x ultrawide and on Retina). Never takes a click.
final class HairlineView: NSView {
    init(frame: CGRect, pixel: CGFloat) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.borderWidth = pixel
        layer?.cornerRadius = Chrome.radius
        layer?.borderColor = Palette.cardBorder.cgColor
    }
    required init?(coder: NSCoder) { fatalError() }
    override var isFlipped: Bool { true }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
    func setBorder(_ c: NSColor, animated: Bool, dur: Double, ease: CAMediaTimingFunction) {
        guard let l = layer else { return }
        if animated {
            let a = CABasicAnimation(keyPath: "borderColor")
            a.fromValue = (l.presentation() ?? l).borderColor
            a.toValue = c.cgColor
            a.duration = dur
            a.timingFunction = ease
            l.add(a, forKey: "borderColor")
        }
        l.borderColor = c.cgColor
    }
}
