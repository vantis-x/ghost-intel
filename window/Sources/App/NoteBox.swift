import AppKit

/// The live note field: the drawn box and the real text view inside it. It needs no window to be built, so
/// `ghost note-selfcheck` can type into the very same object the live picker shows.
final class NoteBox: FlippedView {
    let storage: NSTextStorage          // held here: a text view built by hand does NOT keep its storage alive
    let text: NSTextView
    let scroll: NSScrollView
    let chrome: ChromeView

    init(width: CGFloat, draft: String) {
        let size = CGSize(width: width, height: Layout.noteHeight(lines: 1, width: width))
        let t = Layout.noteText(in: CGRect(origin: .zero, size: size))
        let (storage, _, container) = Chrome.noteStack(draft, width: t.width)
        self.storage = storage
        text = NSTextView(frame: CGRect(origin: .zero, size: t.size), textContainer: container)
        scroll = NSScrollView(frame: t)                          // no scroll bar: it follows the caret and the wheel
        chrome = ChromeView(frame: CGRect(origin: .zero, size: size), kind: .noteField)
        super.init(frame: CGRect(origin: .zero, size: size))

        text.isRichText = false
        text.drawsBackground = false
        text.allowsUndo = true
        text.textContainerInset = .zero
        text.isVerticallyResizable = true
        text.isHorizontallyResizable = false
        text.minSize = CGSize(width: t.width, height: Layout.noteLineHeight)
        text.maxSize = CGSize(width: t.width, height: CGFloat.greatestFiniteMagnitude)
        text.typingAttributes = Chrome.noteAttributes
        text.insertionPointColor = Palette.white                 // white caret, grey selection: no system blue
        text.selectedTextAttributes = [.backgroundColor: Palette.line, .foregroundColor: Palette.white]
        text.isContinuousSpellCheckingEnabled = false            // no red or blue underlines, no rewritten words
        text.isGrammarCheckingEnabled = false
        text.isAutomaticSpellingCorrectionEnabled = false
        text.isAutomaticQuoteSubstitutionEnabled = false
        text.isAutomaticDashSubstitutionEnabled = false
        scroll.drawsBackground = false
        scroll.borderType = .noBorder
        scroll.hasVerticalScroller = false
        scroll.hasHorizontalScroller = false
        scroll.documentView = text
        addSubview(chrome)
        addSubview(scroll)
    }
    required init?(coder: NSCoder) { fatalError() }

    /// Sizes the box to its words (one to four lines, then it scrolls inside itself) and returns the line count.
    @discardableResult
    func fit() -> Int {
        guard let manager = text.layoutManager, let container = text.textContainer else { return 1 }
        chrome.typing = !text.string.isEmpty
        let n = Chrome.noteLines(manager, container)
        let h = Layout.noteHeight(lines: n, width: frame.width)
        if h != frame.height {
            setFrameSize(CGSize(width: frame.width, height: h))
            chrome.frame = bounds
            scroll.frame = Layout.noteText(in: bounds)
            chrome.needsDisplay = true
        }
        text.sizeToFit()
        if n <= Note.maxLines {                  // everything fits: show it from the top
            scroll.contentView.scroll(to: .zero)
            scroll.reflectScrolledClipView(scroll.contentView)
        } else {
            text.scrollRangeToVisible(text.selectedRange())
        }
        return n
    }
}

/// `ghost note-selfcheck [out.png]`: builds the live field with NO window, puts text in it the way typing does, and
/// checks its height and scrolling. With a path it also saves what the field draws. Returns true when all is well.
func noteSelfcheck(png: String?) -> Bool {
    NSApplication.shared.setActivationPolicy(.prohibited)
    var good = true
    func expect(_ ok: Bool, _ what: String) {
        print("\(ok ? "PASS" : "FAIL")  live field: \(what)")
        if !ok { good = false }
    }
    func type(_ box: NoteBox, _ words: String) -> Int {
        box.text.insertText(words, replacementRange: NSRange(location: 0, length: box.text.string.utf16.count))
        box.text.setSelectedRange(NSRange(location: box.text.string.utf16.count, length: 0))
        return box.fit()
    }
    // a wide card (label, words and keys in one row) and a narrow one (words under the label)
    let wide: CGFloat = 849, narrow: CGFloat = 486
    let long = String(repeating: "word ", count: 400)
    var box = NoteBox(width: wide, draft: "")
    for (width, extra, name) in [(wide, 0, "wide"), (narrow, 26, "narrow")] {
        box = NoteBox(width: width, draft: "")
        expect(box.fit() == 1 && Int(box.frame.height) == 48 + extra, "\(name): empty is one line, \(48 + extra) pt")
        for (n, base) in [(1, 48), (2, 68), (4, 108), (9, 108), (2, 68)] {
            let h = base + extra
            let got = type(box, Array(repeating: "a line", count: n).joined(separator: "\n"))
            expect(got == n && Int(box.frame.height) == h && box.scroll.frame.height == CGFloat(base - 28) && box.scroll.frame.maxY == CGFloat(h - 14),
                   "\(name): \(n) lines typed gives \(h) pt (got \(got) lines, \(Int(box.frame.height)) pt)")
            let top = box.scroll.contentView.bounds.minY
            expect(n <= Note.maxLines ? top == 0 : top == CGFloat(n - Note.maxLines) * Layout.noteLineHeight,
                   "\(name): \(n) lines: scrolled to \(Int(top))")
        }
        expect(type(box, long) > 4 && Int(box.frame.height) == 108 + extra && box.text.string == long, "\(name): 2,000 characters wrap, stay whole, 4 lines shown")
    }
    expect(Note.clean(box.text.string)?.count == 1999, "what it sends is the whole note (the last space trimmed)")
    expect(NoteBox(width: narrow, draft: "kept\nwords").fit() == 2, "words put back open at their own height")
    if let path = png {
        _ = type(box, "bigger type\nand more room above the button")
        if let rep = box.bitmapImageRepForCachingDisplay(in: box.bounds) {
            box.cacheDisplay(in: box.bounds, to: rep)
            try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: path))
        }
    }
    return good
}
