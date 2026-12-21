import AppKit

/// Vantis deck language: black, white and greys only. No accent colour anywhere in the window's own chrome.
enum Palette {
    static let ground = NSColor(white: 0.04, alpha: 1)                                   // near-black
    static let offWhite = NSColor(red: 0.957, green: 0.945, blue: 0.925, alpha: 1)       // #F4F1EC
    static let white = NSColor.white
    static let grey = NSColor(white: 0.541, alpha: 1)                                    // #8A8A8A
    static let line = NSColor(white: 0.227, alpha: 1)                                    // #3A3A3A
    static let cardBorder = grey.withAlphaComponent(0.6)                                 // resting card border: grey
    static let cardBorderHot = offWhite                                                  // hovered: off-white
    static let cardBorderPick = white                                                    // the pick: full white
}

enum Chrome {
    static let radius: CGFloat = 10      // card corners

    /// JetBrains Mono if it is installed, else the system monospaced face. Never downloaded.
    static func mono(_ size: CGFloat, _ weight: NSFont.Weight = .medium) -> NSFont {
        let name = weight == .semibold || weight == .bold ? "JetBrainsMono-Bold" : "JetBrainsMono-Medium"
        return NSFont(name: name, size: size) ?? NSFont.monospacedSystemFont(ofSize: size, weight: weight)
    }

    /// Draws spaced text. `kern` adds space after every letter, so the trailing space is taken off when centering.
    static func spaced(_ text: String, font: NSFont, color: NSColor, kern: CGFloat, at p: CGPoint) {
        NSAttributedString(string: text, attributes: [.font: font, .foregroundColor: color, .kern: kern]).draw(at: p)
    }
    static func spacedSize(_ text: String, font: NSFont, kern: CGFloat) -> CGSize {
        let sz = NSAttributedString(string: text, attributes: [.font: font, .kern: kern]).size()
        return CGSize(width: sz.width - kern, height: sz.height)
    }
    static func spacedCentered(_ text: String, font: NSFont, color: NSColor, kern: CGFloat, in r: CGRect) {
        let sz = spacedSize(text, font: font, kern: kern)
        spaced(text, font: font, color: color, kern: kern, at: CGPoint(x: r.midX - sz.width / 2, y: r.midY - sz.height / 2))
    }

    static func hairline(_ rect: CGRect, hot: Bool = false) {
        let p = NSBezierPath(roundedRect: rect.insetBy(dx: 0.5, dy: 0.5), xRadius: radius, yRadius: radius)
        p.lineWidth = 1
        (hot ? Palette.cardBorderHot : Palette.cardBorder).setStroke()
        p.stroke()
    }

    /// Number tab above the card's top-left corner (outside the page): sharp, thin border, mono.
    static func badge(_ number: Int, tab r: CGRect) {
        Palette.ground.withAlphaComponent(0.9).setFill()
        r.fill()
        Palette.offWhite.withAlphaComponent(0.55).setStroke()
        let p = NSBezierPath(rect: r.insetBy(dx: 0.5, dy: 0.5)); p.lineWidth = 1; p.stroke()
        spacedCentered("\(number)", font: mono(12), color: Palette.offWhite, kern: 2, in: r)
    }

    /// The Ghost Intel ghost, white. One filled path ported from brand-kit/logos/ghost-intel-icon-on-dark.svg
    /// (128 x 128 box, y down, even-odd so the two eyes are cut out). Drawn into a square; the view is flipped, so y matches the SVG.
    static func ghostIcon(in r: CGRect) {
        let k = r.width / 128
        func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: r.minX + x * k, y: r.minY + y * k) }
        let p = CGMutablePath()
        p.move(to: pt(35, 51.75))
        p.addCurve(to: pt(87, 12), control1: pt(42.5, 30), control2: pt(66, 12))
        p.addCurve(to: pt(111, 37.5), control1: pt(101.5, 12), control2: pt(111, 21))
        p.addCurve(to: pt(108.5, 51.75), control1: pt(111, 42.25), control2: pt(110, 47.25))
        p.addCurve(to: pt(95.5, 95.25), control1: pt(103.75, 66), control2: pt(99.5, 79.5))
        p.addLine(to: pt(66, 116))
        p.addCurve(to: pt(71, 95.25), control1: pt(67.75, 109), control2: pt(69.25, 102.25))
        p.addLine(to: pt(41.5, 116))
        p.addCurve(to: pt(46.5, 95.25), control1: pt(43.25, 109), control2: pt(44.75, 102.25))
        p.addLine(to: pt(17, 116))
        p.addCurve(to: pt(35, 51.75), control1: pt(22, 95.25), control2: pt(27.75, 72.5))
        p.closeSubpath()
        p.move(to: pt(49, 46)); p.addLine(to: pt(68.25, 46)); p.addLine(to: pt(65, 55.5)); p.addLine(to: pt(45.75, 55.5)); p.closeSubpath()
        p.move(to: pt(78.75, 46)); p.addLine(to: pt(98, 46)); p.addLine(to: pt(94.75, 55.5)); p.addLine(to: pt(75.5, 55.5)); p.closeSubpath()
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        ctx.saveGState()
        ctx.setFillColor(Palette.white.cgColor)
        ctx.addPath(p)
        ctx.fillPath(using: .evenOdd)
        ctx.restoreGState()
    }

    /// The Vantis mark: VANTIS (white, wide) over GHOST INTEL (grey, quieter). Always smaller than the question.
    static func brandMark(in r: CGRect) {
        ghostIcon(in: CGRect(x: r.minX, y: r.midY - Layout.markIconSize / 2, width: Layout.markIconSize, height: Layout.markIconSize))
        let r = CGRect(x: r.minX + Layout.markIconSize + Layout.markIconGap, y: r.minY,
                       width: r.width - Layout.markIconSize - Layout.markIconGap, height: r.height)
        let v = mono(12, .semibold), g = mono(9)
        let vs = spacedSize("VANTIS", font: v, kern: 8), gs = spacedSize("GHOST INTEL", font: g, kern: 3)
        let total = vs.height + 5 + gs.height
        let y = r.midY - total / 2
        spaced("VANTIS", font: v, color: Palette.white, kern: 8, at: CGPoint(x: r.minX, y: y))
        spaced("GHOST INTEL", font: g, color: Palette.grey, kern: 3, at: CGPoint(x: r.minX, y: y + vs.height + 5))
    }

    /// The strip: dark see-through, sharp, 1px grey border. Brand mark at the left, DECIDING + question centered.
    static func banner(_ moment: Moment, rect: CGRect) {
        let question = moment.questionText
        Palette.ground.withAlphaComponent(0.78).setFill()
        rect.fill()
        Palette.line.setStroke()
        let p = NSBezierPath(rect: rect.insetBy(dx: 0.5, dy: 0.5)); p.lineWidth = 1; p.stroke()
        brandMark(in: Layout.brandMark(in: rect))
        let t = Layout.bannerText(in: rect)
        let lf = mono(12), qf = NSFont.systemFont(ofSize: 22, weight: .medium)
        let lh = spacedSize("DECIDING", font: lf, kern: 3).height, qh = qf.boundingRectForFont.height
        let top = rect.midY - (lh + 6 + qh) / 2
        spacedCentered(moment.decidingLabel, font: lf, color: Palette.grey, kern: 3, in: CGRect(x: t.minX, y: top, width: t.width, height: lh))
        if let w = moment.waitingText {             // the one queue: how many more, and whose turn is next
            let q = Layout.queueText(in: rect)
            let cf = mono(12, .semibold), nf = NSFont.systemFont(ofSize: 14, weight: .medium)
            let right = NSMutableParagraphStyle(); right.alignment = .right; right.lineBreakMode = .byTruncatingTail
            let c = NSAttributedString(string: w.count, attributes: [.font: cf, .foregroundColor: Palette.offWhite, .kern: 2, .paragraphStyle: right])
            let n = NSAttributedString(string: w.next, attributes: [.font: nf, .foregroundColor: Palette.grey, .paragraphStyle: right])
            let ch = c.size().height, nh = w.next.isEmpty ? 0 : n.size().height
            let y = q.midY - (ch + (nh > 0 ? 5 + nh : 0)) / 2
            c.draw(in: CGRect(x: q.minX, y: y, width: q.width, height: ch))
            if nh > 0 { n.draw(in: CGRect(x: q.minX, y: y + ch + 5, width: q.width, height: nh)) }
        }
        let para = NSMutableParagraphStyle()
        para.lineBreakMode = .byTruncatingTail
        para.alignment = .center
        NSAttributedString(string: question, attributes: [.font: qf, .foregroundColor: Palette.white, .paragraphStyle: para])
            .draw(in: CGRect(x: t.minX, y: top + lh + 6, width: t.width, height: qh))
    }

    /// "NONE OF THESE": dark see-through rectangle, 1px light border, spaced uppercase mono. Hover inverts to an
    /// off-white ground with dark text. No colour, no radius, no glow, no shadow.
    static func noneButton(_ rect: CGRect, hot: Bool, label: String = "NONE OF THESE") {
        (hot ? Palette.offWhite : Palette.ground.withAlphaComponent(0.85)).setFill()
        rect.fill()
        Palette.offWhite.withAlphaComponent(hot ? 1 : 0.9).setStroke()
        let p = NSBezierPath(rect: rect.insetBy(dx: 0.5, dy: 0.5)); p.lineWidth = 1; p.stroke()
        spacedCentered(label.uppercased(), font: mono(15, .semibold), color: hot ? Palette.ground : Palette.offWhite, kern: 3, in: rect)
    }

    /// "THIS IS IT" (a refine round) or "YES, I'M DONE": the same box as None, but solid off-white at rest, so the way out of the
    /// loop is the easiest thing to find. Hover goes plain white. No colour, no radius, no glow.
    static func doneButton(_ rect: CGRect, hot: Bool, label: String) {
        (hot ? Palette.white : Palette.offWhite).setFill()
        rect.fill()
        spacedCentered(label.uppercased(), font: mono(15, .semibold), color: Palette.ground, kern: 3, in: rect)
    }

    /// The earlier rounds: "EARLIER" in grey, then each pick, newest last; the oldest ones are dropped first when it does not fit.
    static func historyStrip(_ items: [String], rect: CGRect) {
        guard !items.isEmpty, rect.width > 0 else { return }
        let lf = mono(12), f = NSFont.systemFont(ofSize: 15, weight: .medium)
        let lw = spacedSize("EARLIER", font: lf, kern: 2).width
        let lh = spacedSize("EARLIER", font: lf, kern: 2).height
        spaced("EARLIER", font: lf, color: Palette.grey, kern: 2, at: CGPoint(x: rect.minX, y: rect.midY - lh / 2))
        let room = rect.width - lw - 14
        var shown = items
        func text(_ a: [String]) -> String { (items.count > a.count ? "\u{2026}  " : "") + a.joined(separator: "   \u{00B7}   ") }
        while shown.count > 1 && NSAttributedString(string: text(shown), attributes: [.font: f]).size().width > room { shown.removeFirst() }
        let para = NSMutableParagraphStyle(); para.lineBreakMode = .byTruncatingTail
        let s = NSAttributedString(string: text(shown), attributes: [.font: f, .foregroundColor: NSColor(white: 1, alpha: 0.78), .paragraphStyle: para])
        let h = s.size().height
        s.draw(in: CGRect(x: rect.minX + lw + 14, y: rect.midY - h / 2, width: room, height: h))
    }

    // ---- the note (`--note` only): soft, rounded, translucent. Black, white and greys, like everything else. ----

    static func rounded(_ r: CGRect, _ radius: CGFloat, fill: NSColor? = nil, border: NSColor? = nil) {
        if let f = fill {
            f.setFill()
            NSBezierPath(roundedRect: r, xRadius: radius, yRadius: radius).fill()
        }
        if let b = border {
            b.setStroke()
            let p = NSBezierPath(roundedRect: r.insetBy(dx: 0.5, dy: 0.5), xRadius: radius - 0.5, yRadius: radius - 0.5)
            p.lineWidth = 1
            p.stroke()
        }
    }

    /// Plain (not spaced) text, centred up and down on `midY`.
    static func plain(_ text: String, font: NSFont, color: NSColor, x: CGFloat, midY: CGFloat) {
        let a = NSAttributedString(string: text, attributes: [.font: font, .foregroundColor: color])
        a.draw(at: CGPoint(x: x, y: midY - a.size().height / 2))
    }
    static func width(_ text: String, _ font: NSFont) -> CGFloat {
        NSAttributedString(string: text, attributes: [.font: font]).size().width.rounded(.up)
    }

    /// A small rounded key cap.
    static func keyCap(_ r: CGRect, _ text: String, font: NSFont, color: NSColor) {
        rounded(r, 5, fill: NSColor(white: 1, alpha: 0.08), border: NSColor(white: 1, alpha: 0.28))
        plain(text, font: font, color: color, x: r.midX - width(text, font) / 2, midY: r.midY)
    }

    static let pillFont = NSFont.systemFont(ofSize: 14, weight: .medium)
    static let pillKeyFont = NSFont.systemFont(ofSize: 11, weight: .medium)
    static let pillGap: CGFloat = 9
    static var pillKeyWidth: CGFloat { width(Note.buttonKey, pillKeyFont) + 12 }
    static var pillContentWidth: CGFloat { width(Note.button, pillFont) + pillGap + pillKeyWidth }

    /// "Add a note" on the hovered card: a pill with fully round ends. The dark base keeps it readable on a white page.
    static func addNotePill(_ rect: CGRect, hot: Bool) {
        let radius = rect.height / 2
        rounded(rect, radius, fill: Palette.ground.withAlphaComponent(0.82))
        rounded(rect, radius, fill: NSColor(white: 1, alpha: hot ? 0.22 : 0.10), border: NSColor(white: 1, alpha: hot ? 0.60 : 0.30))
        let x = (rect.midX - pillContentWidth / 2).rounded()
        plain(Note.button, font: pillFont, color: hot ? Palette.white : Palette.offWhite, x: x, midY: rect.midY)
        keyCap(CGRect(x: x + width(Note.button, pillFont) + pillGap, y: rect.midY - 9, width: pillKeyWidth, height: 18),
               Note.buttonKey, font: pillKeyFont, color: Palette.offWhite)
    }

    static var hintKeyFont: NSFont { mono(16.5, .semibold) }
    static var hintFont: NSFont { mono(19.5) }
    static let hintKern: CGFloat = 1.5
    static let hintKeyHeight: CGFloat = 27
    static var hintKeyWidth: CGFloat { spacedSize(Note.alwaysKey, font: hintKeyFont, kern: 1).width.rounded(.up) + 18 }
    static let hintKeyGap: CGFloat = 12
    static var hintTextSize: CGSize { spacedSize(Note.alwaysText, font: hintFont, kern: hintKern) }
    static var hintContentWidth: CGFloat { hintKeyWidth + hintKeyGap + hintTextSize.width.rounded(.up) }

    /// Where the hint's words are drawn: right-aligned in its box, centred up and down.
    static func hintTextRect(in box: CGRect) -> CGRect {
        let sz = hintTextSize
        return CGRect(x: box.maxX - sz.width.rounded(.up), y: box.midY - sz.height / 2, width: sz.width.rounded(.up), height: sz.height)
    }

    /// The always-on hint: key cap, then mono caps in 70% white. Nothing behind it and no border round it, so it stays
    /// below the cards and None while still readable at arm's length.
    static func alwaysHint(_ box: CGRect) {
        let t = hintTextRect(in: box)
        let cap = CGRect(x: t.minX - hintKeyGap - hintKeyWidth, y: box.midY - hintKeyHeight / 2, width: hintKeyWidth, height: hintKeyHeight)
        let ink = NSColor(white: 1, alpha: 0.70)
        rounded(cap, 6, fill: NSColor(white: 1, alpha: 0.08), border: NSColor(white: 1, alpha: 0.28))
        spacedCentered(Note.alwaysKey, font: hintKeyFont, color: ink, kern: 1, in: cap)
        spaced(Note.alwaysText, font: hintFont, color: ink, kern: hintKern, at: t.origin)
    }

    static let noteFont = NSFont.systemFont(ofSize: 16, weight: .regular)
    static let noteLabelFont = NSFont.systemFont(ofSize: 15, weight: .regular)
    static let noteTrailingFont = NSFont.systemFont(ofSize: 12.5, weight: .regular)

    /// Every line is exactly `Layout.noteLineHeight` tall, so the field's height is simple arithmetic.
    static var noteAttributes: [NSAttributedString.Key: Any] {
        let para = NSMutableParagraphStyle()
        para.minimumLineHeight = Layout.noteLineHeight
        para.maximumLineHeight = Layout.noteLineHeight
        para.lineBreakMode = .byWordWrapping
        return [.font: noteFont, .foregroundColor: Palette.white, .paragraphStyle: para]
    }

    /// The one text system the live field and `ghost render` both use, so they wrap in the same places.
    /// The caller must keep the storage (the first value) alive for as long as it uses the other two.
    static func noteStack(_ words: String, width: CGFloat) -> (NSTextStorage, NSLayoutManager, NSTextContainer) {
        let storage = NSTextStorage(string: words, attributes: noteAttributes)
        let manager = NSLayoutManager()
        let box = NSTextContainer(size: CGSize(width: width, height: CGFloat.greatestFiniteMagnitude))
        box.lineFragmentPadding = 0
        manager.addTextContainer(box)
        storage.addLayoutManager(manager)
        return (storage, manager, box)
    }

    /// How many lines the words take (an empty line after a final line break counts).
    static func noteLines(_ manager: NSLayoutManager, _ box: NSTextContainer) -> Int {
        manager.ensureLayout(for: box)
        var h = manager.usedRect(for: box).height
        if manager.extraLineFragmentTextContainer != nil { h = max(h, manager.extraLineFragmentRect.maxY) }
        return max(1, Int((h / Layout.noteLineHeight).rounded()))
    }

    /// The field itself, without the typed words: soft dark fill, hairline border (brighter once there are words),
    /// "This one, but" leading, the keys at the right. Label and keys sit in the field's first row.
    static func noteField(_ rect: CGRect, typing: Bool) {
        rounded(rect, Layout.noteRadius, fill: NSColor(white: 0.07, alpha: 0.92), border: NSColor(white: 1, alpha: typing ? 0.38 : 0.18))
        let midY = rect.minY + Layout.notePadY + Layout.noteLineHeight / 2 + 1      // the first row
        plain(Note.label, font: noteLabelFont, color: Palette.grey, x: rect.minX + Layout.notePadX, midY: midY)
        plain(Note.hint, font: noteTrailingFont, color: Palette.grey,
              x: rect.maxX - Layout.notePadX - width(Note.hint, noteTrailingFont), midY: midY)
    }

    /// `ghost render` only: the words as the live field shows them with the caret at the end (last lines in view).
    static func noteWords(_ words: String, in t: CGRect) {
        let (storage, manager, box) = noteStack(words, width: t.width)
        defer { withExtendedLifetime(storage) {} }
        let lines = noteLines(manager, box)
        let scrolled = CGFloat(max(0, lines - Note.maxLines)) * Layout.noteLineHeight
        NSGraphicsContext.saveGraphicsState()
        NSBezierPath(rect: CGRect(x: t.minX, y: t.minY, width: t.width + 2, height: t.height)).addClip()
        let origin = CGPoint(x: t.minX, y: t.minY - scrolled)
        var caret = CGPoint(x: t.minX, y: t.minY)
        if storage.length > 0 {
            manager.drawGlyphs(forGlyphRange: manager.glyphRange(for: box), at: origin)
            if words.hasSuffix("\n") {
                caret.y = origin.y + manager.extraLineFragmentRect.minY
            } else {
                let last = manager.numberOfGlyphs - 1
                let line = manager.lineFragmentRect(forGlyphAt: last, effectiveRange: nil)
                let end = manager.boundingRect(forGlyphRange: NSRange(location: last, length: 1), in: box).maxX
                caret = CGPoint(x: origin.x + end + 1, y: origin.y + line.minY)
            }
        }
        Palette.white.setFill()
        CGRect(x: caret.x, y: caret.y + 1, width: 1, height: Layout.noteLineHeight - 2).fill()
        NSGraphicsContext.restoreGraphicsState()
    }
}

/// A flipped container (top-left origin) so card windows use the same coordinates as the layout math.
class FlippedView: NSView { override var isFlipped: Bool { true } }

/// A flipped view whose only job is to draw one piece of chrome and catch the click.
final class ChromeView: NSView {
    enum Kind { case badge(Int), none, hit, banner(Moment), addNote, alwaysHint, noteField, noneLabeled(String), done(String), history([String]) }
    let kind: Kind
    var hot = false { didSet { needsDisplay = true } }
    var typing = false { didSet { if typing != oldValue { needsDisplay = true } } }
    var onClick: (() -> Void)?
    init(frame: CGRect, kind: Kind) { self.kind = kind; super.init(frame: frame) }
    required init?(coder: NSCoder) { fatalError() }
    override var isFlipped: Bool { true }
    override var acceptsFirstResponder: Bool { false }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }   // a click must work on a window that is not key
    override func mouseDown(with event: NSEvent) { onClick?() }
    override func scrollWheel(with event: NSEvent) {}            // the wheel never scrolls the page under the card
    override func draw(_ dirty: NSRect) {
        switch kind {
        case .badge(let n): Chrome.badge(n, tab: bounds)
        case .none: Chrome.noneButton(bounds, hot: hot)
        case .hit: break
        case .banner(let m): Chrome.banner(m, rect: bounds)
        case .addNote: Chrome.addNotePill(bounds, hot: hot)
        case .alwaysHint: Chrome.alwaysHint(bounds)
        case .noteField: Chrome.noteField(bounds, typing: typing)
        case .noneLabeled(let l): Chrome.noneButton(bounds, hot: hot, label: l)
        case .done(let l): Chrome.doneButton(bounds, hot: hot, label: l)
        case .history(let items): Chrome.historyStrip(items, rect: bounds)
        }
    }
}
