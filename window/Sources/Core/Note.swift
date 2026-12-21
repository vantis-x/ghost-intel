import CoreGraphics
import Foundation

/// The optional "this one, but..." line (only with `--note`). Pure rules, no window code.
enum Note {
    static let maxLength = 2000
    static let label = "This one, but"                  // sentence case: a person reads it
    static let hint = "Return to send \u{00B7} Esc to cancel"
    static let button = "Add a note"
    static let buttonKey = "Tab"
    static let alwaysKey = "TAB"                        // the always-on hint: a small system label, so mono caps
    static let alwaysText = "ADD A NOTE TO YOUR PICK"
    static let maxLines = 4                             // the field grows to this many lines, then scrolls

    /// What a command from the keyboard does inside the field.
    enum KeyAction: Equatable { case send, lineBreak, cancel, swallow, pass }
    static func key(command: String, shift: Bool) -> KeyAction {
        switch command {
        case "insertNewline:": return shift ? .lineBreak : .send
        case "insertNewlineIgnoringFieldEditor:", "insertLineBreak:": return .lineBreak
        case "cancelOperation:": return .cancel
        case "insertTab:", "insertBacktab:": return .swallow      // nowhere else to go
        default: return .pass
        }
    }

    /// What goes into the JSON: trimmed, line breaks kept, at most 2,000 characters; nil when nothing was typed.
    /// Length is counted in Unicode code points (what Python's len() counts), and a letter or emoji is never cut in half.
    static func clean(_ raw: String?) -> String? {
        guard let raw = raw else { return nil }
        let flat = String(raw.map { c -> Character in
            if c.isNewline { return "\n" }                // every kind of line break (also \r\n) is one "\n"
            return c.unicodeScalars.first?.properties.generalCategory == .control ? " " : c
        }).trimmingCharacters(in: .whitespacesAndNewlines)
        var out = "", n = 0
        for c in flat {
            n += c.unicodeScalars.count
            if n > maxLength { break }
            out.append(c)
        }
        out = out.trimmingCharacters(in: .whitespacesAndNewlines)
        return out.isEmpty ? nil : out
    }

    /// Which system hot keys may be held right now. A held hot key takes that key away from every app, so:
    /// - while the note line is open NOTHING is held: the line itself reads Return, Esc and every letter
    /// - Esc (= None) is held while the cards are up
    /// - Tab is held only with `--note`, only while a card is hovered, and only after the mouse has moved
    ///   (a card that appears under a resting mouse must not take Tab from someone who is typing)
    static func keys(noteMode: Bool, noteOpen: Bool, hovered: Int, mouseMoved: Bool, finished: Bool) -> (esc: Bool, tab: Bool) {
        if finished || noteOpen { return (false, false) }
        return (true, noteMode && hovered >= 0 && mouseMoved)
    }
}

/// What the note line does with each thing that can happen to it. The window only carries these answers out.
struct NoteFlow {
    private(set) var card: Int? = nil              // the chosen card while its line is open
    private var drafts: [Int: String] = [:]        // words kept when the line closed without the user asking
    private(set) var opens = 0                     // how many times the line was opened
    private(set) var cancels = 0                   // how many times Esc closed it without sending

    enum Click: Equatable {
        case pick         // a plain pick of what was clicked
        case ignore       // the chosen card itself: Return is the only way to send
    }

    /// Opens the line on a card and returns the words to put back in it.
    mutating func open(_ i: Int) -> String {
        card = i
        opens += 1
        return drafts[i] ?? ""
    }

    /// A click on a card (nil = None). The second click of a double click on "Add a note" lands on the chosen card,
    /// so that card never sends. Any other card is still a plain pick.
    func click(_ i: Int?) -> Click { card != nil && i == card ? .ignore : .pick }

    /// The user pressed Esc: back to the cards, the words are gone.
    mutating func escape() {
        if let c = card { drafts[c] = nil; cancels += 1 }
        card = nil
    }

    /// The user clicked into another app: back to the cards (Esc and None work again). The words wait for that card.
    mutating func lostKeyboard(typed: String) {
        if let c = card { drafts[c] = typed }
        card = nil
    }
}
