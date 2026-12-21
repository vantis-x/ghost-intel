import AppKit
import WebKit

/// `ghost render`: the same layout drawn OFFSCREEN to a PNG. No window is ever ordered in.
final class Renderer: NSObject, WKNavigationDelegate {
    let moment: Moment
    let display: CGSize
    let opacity: CGFloat
    let hover: Int?
    var noneHot = false
    var checkScroll = false
    var noteMode = false               // --note: the always-on hint, and "Add a note" on the hovered card
    var pillHot = false                // --mouse on the pill
    var checkNote = false              // --check-note: the sizes of the note chrome, on stderr
    var noteOpen: Int? = nil           // --note-open: that card is chosen and its note line is open
    var noteText = ""
    var doneHot = false                // --mouse on "This is it"
    var laterHot = false               // --mouse on "Decide later"
    var expand = false                 // --expand: the hovered card shows its full page (what resting the mouse on it does)
    let bgPath: String?
    let safeTop: CGFloat = Layout.defaultSafeTop
    var loaded = 0
    var snapshots: [Int: NSImage] = [:]

    init(moment: Moment, display: CGSize, opacity: CGFloat, hover: Int?, bgPath: String?) {
        self.moment = moment; self.display = display; self.opacity = opacity; self.hover = hover; self.bgPath = bgPath
    }

    func pump(until done: () -> Bool, timeout: TimeInterval) -> Bool {
        let end = Date().addingTimeInterval(timeout)
        while !done() && Date() < end { RunLoop.main.run(mode: .default, before: Date().addingTimeInterval(0.02)) }
        return done()
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { loaded += 1 }

    /// `--check-scroll`: per card, on stderr: the page's overflow setting and the width of a scroll bar inside it
    /// (a probe box). Without the fix the width is 12 px, with it 0. This does NOT test the wheel, and it cannot
    /// show the native scroll bar of the live window (see NOT PROVEN).
    func scrollReport(_ views: [WKWebView]) throws {
        var done = 0
        let js = """
        JSON.stringify({overflow: getComputedStyle(document.documentElement).overflow,
          pageTallerThanCard: document.documentElement.scrollHeight > document.documentElement.clientHeight,
          scrollbarWidthPx: (function(){var el=document.createElement('div');el.style.cssText='width:50px;height:50px;overflow:scroll;position:absolute;top:-999px';
            document.body.appendChild(el);var w=el.offsetWidth-el.clientWidth;document.body.removeChild(el);return w;})()})
        """
        for (i, wv) in views.enumerated() {
            wv.evaluateJavaScript(js) { r, e in
                FileHandle.standardError.write(Data("card \(i + 1): \(r.map { "\($0)" } ?? "error \(String(describing: e))")\n".utf8))
                done += 1
            }
        }
        guard pump(until: { done == views.count }, timeout: 10) else { throw MomentError(description: "scroll check timed out") }
    }

    func render(to out: String) throws {
        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        let cards = Layout.cards(display: display, count: moment.options.count, safeTop: safeTop)
        var views: [WKWebView] = []
        for (i, r) in cards.enumerated() {
            let wv = WKWebView(frame: CGRect(origin: .zero, size: r.size), configuration: Page.configuration())
            wv.pageZoom = r.width / Layout.viewportW
            wv.navigationDelegate = self
            wv.loadHTMLString(moment.options[i], baseURL: nil)
            views.append(wv)
        }
        _ = pump(until: { self.loaded >= views.count }, timeout: 15)
        _ = pump(until: { false }, timeout: 0.6)                      // let fonts and layout settle
        if checkScroll { try scrollReport(views) }
        if let h = hover, expand, views.indices.contains(h) {
            var done = false
            views[h].evaluateJavaScript("window.__ghostHover && window.__ghostHover(true, true)") { _, _ in done = true }
            _ = pump(until: { done }, timeout: 5)
            _ = pump(until: { false }, timeout: 0.4)
        }
        for (i, wv) in views.enumerated() {
            let cfg = WKSnapshotConfiguration()
            cfg.rect = wv.bounds
            cfg.snapshotWidth = NSNumber(value: Double(cards[i].width))
            wv.takeSnapshot(with: cfg) { img, _ in self.snapshots[i] = img ?? NSImage(size: cards[i].size) }
        }
        guard pump(until: { self.snapshots.count == views.count }, timeout: 15) else {
            throw MomentError(description: "page snapshots timed out")
        }

        let W = Int(display.width), H = Int(display.height)
        guard let ctx = CGContext(data: nil, width: W, height: H, bitsPerComponent: 8, bytesPerRow: 0,
                                  space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
            throw MomentError(description: "cannot make bitmap")
        }
        let gc = NSGraphicsContext(cgContext: ctx, flipped: true)
        ctx.translateBy(x: 0, y: CGFloat(H)); ctx.scaleBy(x: 1, y: -1)     // top-left origin, like the layout math
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = gc
        drawBackground(CGRect(x: 0, y: 0, width: W, height: H))
        for (i, r) in cards.enumerated() {
            let dimmed = noteOpen != nil && noteOpen != i      // note open: the other cards step back
            if dimmed { ctx.saveGState(); ctx.setAlpha(CGFloat(Motion.noteDim)); ctx.beginTransparencyLayer(auxiliaryInfo: nil) }
            let hot = noteOpen == nil ? hover == i : noteOpen == i
            NSGraphicsContext.saveGraphicsState()
            NSBezierPath(roundedRect: r, xRadius: Chrome.radius, yRadius: Chrome.radius).addClip()
            snapshots[i]!.draw(in: r, from: .zero, operation: .sourceOver, fraction: hot || dimmed ? 1.0 : opacity,
                               respectFlipped: true, hints: nil)
            NSGraphicsContext.restoreGraphicsState()
            Chrome.hairline(r, hot: hot)
            Chrome.badge(i + 1, tab: Layout.tab(for: r))
            if noteMode && noteOpen == nil && hover == i { Chrome.addNotePill(Layout.addNotePill(for: r), hot: pillHot) }
            if dimmed { ctx.endTransparencyLayer(); ctx.restoreGState() }
        }
        Chrome.banner(moment, rect: Layout.banner(cards: cards))
        if let i = noteOpen {              // None and the hint are put away while the field is open (Esc goes back)
            let probe = Layout.noteText(in: Layout.noteLine(for: cards[i]))
            let (storage, manager, box) = Chrome.noteStack(noteText, width: probe.width)
            let n = withExtendedLifetime(storage) { Chrome.noteLines(manager, box) }
            let line = Layout.noteLine(for: cards[i], lines: n)
            Chrome.noteField(line, typing: !noteText.isEmpty)
            Chrome.noteWords(noteText, in: Layout.noteText(in: line))
            if checkNote { report("note lines=\(n) height=\(Int(line.height)) textWidth=\(Int(probe.width))") }
        } else {
            Chrome.noneButton(Layout.noneControl(display: display, cards: cards), hot: noneHot, label: moment.noneLabel ?? "NONE OF THESE")
            if let l = moment.doneLabel { Chrome.doneButton(Layout.doneControl(display: display, cards: cards), hot: doneHot, label: l) }
            if moment.canLater { Chrome.noneButton(Layout.laterControl(display: display, cards: cards, done: moment.doneLabel != nil), hot: laterHot, label: "DECIDE LATER") }
            if noteMode { Chrome.alwaysHint(Layout.alwaysHint(display: display, cards: cards, later: moment.canLater ? Layout.laterControl(display: display, cards: cards, done: moment.doneLabel != nil) : .zero)) }
        }
        Chrome.historyStrip(moment.history, rect: Layout.historyStrip(display: display, cards: cards, done: moment.doneLabel != nil, later: moment.canLater))
        if checkNote {                     // measured with the real fonts, which the logic tests cannot do
            let pill = Layout.addNotePill(for: cards[0])
            report("probe \(Int(cards[0].midX)) \(Int(cards[0].midY)) \(Int(pill.midX)) \(Int(pill.midY))")
            report("fits hint \(Int(Chrome.hintContentWidth)) of \(Int(Layout.alwaysHintSize.width))")
            let words = Chrome.hintTextRect(in: Layout.alwaysHint(display: display, cards: cards, later: moment.canLater ? Layout.laterControl(display: display, cards: cards, done: moment.doneLabel != nil) : .zero))
            report("hinttext height=\(Int(words.height.rounded())) keyheight=\(Int(Chrome.hintKeyHeight)) of \(Int(Layout.alwaysHintSize.height))")
            report("fits pill \(Int(Chrome.pillContentWidth + 24)) of \(Int(Layout.addNoteSize.width))")
            report("fits label \(Int(Chrome.width(Note.label, Chrome.noteLabelFont) + 8)) of \(Int(Layout.noteLabelWidth))")
            report("fits keys \(Int(Chrome.width(Note.hint, Chrome.noteTrailingFont))) of \(Int(Layout.noteTrailingWidth))")
        }
        NSGraphicsContext.restoreGraphicsState()
        guard let cg = ctx.makeImage(),
              let png = NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:]) else {
            throw MomentError(description: "cannot encode png")
        }
        try png.write(to: URL(fileURLWithPath: out))
    }

    func report(_ s: String) { FileHandle.standardError.write(Data((s + "\n").utf8)) }

    /// The user's work, stood in for: a supplied picture, or a neutral dark desk with faint text bars so the see-through is visible.
    func drawBackground(_ r: CGRect) {
        if let p = bgPath, let img = NSImage(contentsOfFile: p) {
            img.draw(in: r, from: .zero, operation: .copy, fraction: 1, respectFlipped: true, hints: nil)
            return
        }
        NSColor(red: 0.075, green: 0.082, blue: 0.098, alpha: 1).setFill()
        r.fill()
        var seed: UInt64 = 7
        func rnd() -> CGFloat { seed = seed &* 6364136223846793005 &+ 1442695040888963407; return CGFloat((seed >> 33) % 1000) / 1000 }
        var y: CGFloat = 40
        while y < r.height - 30 {
            let indent = CGFloat(Int(rnd() * 4)) * 28
            var x = 60 + indent
            let hue = rnd()
            while x < r.width - 80 && x < 60 + indent + 700 {
                let w = 30 + rnd() * 150
                NSColor(white: 1, alpha: 0.05 + 0.04 * hue).setFill()
                NSBezierPath(roundedRect: CGRect(x: x, y: y, width: w, height: 9), xRadius: 4, yRadius: 4).fill()
                x += w + 12
            }
            y += 26
        }
        // a second column of "work" on the right half
        y = 40
        while y < r.height - 30 {
            var x = r.width / 2 + 80
            while x < r.width - 120 && x < r.width / 2 + 780 {
                let w = 24 + rnd() * 130
                NSColor(red: 0.45, green: 0.62, blue: 0.95, alpha: 0.05 + 0.05 * rnd()).setFill()
                NSBezierPath(roundedRect: CGRect(x: x, y: y, width: w, height: 9), xRadius: 4, yRadius: 4).fill()
                x += w + 12
            }
            y += 26
        }
    }
}
