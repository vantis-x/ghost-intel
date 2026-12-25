import CoreGraphics
import Foundation
import AppKit
import WebKit

/// The page chooses only a mode. It can supply neither a command nor a URL.
enum FeedbackStar {
    static let repo = "vantis-x/ghost-intel"

    /// closed = the person closed the card while gh ran: the star still counts, but no browser may open behind their back.
    static func act(_ mode: String, closed: () -> Bool = { false }, run: ([String], Int) -> Bool) -> String {
        if mode == "direct" {
            return run(["gh", "api", "-X", "PUT", "/user/starred/" + repo], 8) ? "starred" : "failed"
        }
        guard mode == "page", !closed() else { return "failed" }
        return run(["/usr/bin/open", "https://github.com/" + repo], 8) ? "opened" : "failed"
    }

    // Match star_mode even when the window inherits a minimal PATH. Never search the project via ".".
    private static func ghPath(_ env: [String: String]) -> String? {
        let path = (env["PATH"] ?? "").split(separator: ":").map(String.init)
        let home = env["HOME"] ?? NSHomeDirectory()
        let folders = path + [home + "/.local/bin", "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"]
        let files = FileManager.default
        for folder in folders where folder.hasPrefix("/") {
            let file = folder + "/gh"
            var directory: ObjCBool = false
            if files.fileExists(atPath: file, isDirectory: &directory), !directory.boolValue,
               files.isExecutableFile(atPath: file) { return file }
        }
        return nil
    }

    private static func execute(_ command: [String], seconds: Int) -> Bool {
        let env = ProcessInfo.processInfo.environment
        guard let file = command.first == "gh" ? ghPath(env) : command.first else { return false }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: file)
        process.arguments = Array(command.dropFirst())
        process.environment = env.merging(["GH_HOST":"github.com","GH_PROMPT_DISABLED":"1","GH_NO_UPDATE_NOTIFIER":"1"]) { _, v in v }
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        let finished = DispatchSemaphore(value: 0)
        process.terminationHandler = { _ in finished.signal() }
        do { try process.run() } catch { return false }
        if finished.wait(timeout: .now() + .seconds(seconds)) == .timedOut {
            if process.isRunning { process.terminate() }
            return false
        }
        return process.terminationStatus == 0
    }

    // The card closes at once even while a star is on its way. The process then stays, with no window, until the star has its answer.
    private static var current: Int?
    static var waiting: Bool { current != nil }
    private(set) static var closed = false
    private static var whenSettled: ((String) -> Void)?

    static func begin(_ attempt: Int) { current = attempt }

    static func settle(_ result: String, attempt: Int) {
        guard current == attempt else { return }
        current = nil
        whenSettled?(result)
        whenSettled = nil
    }

    /// Give the card's answer to `send`: now, or once the star on its way has landed or failed. The answer is saved to the draft file
    /// first, so stopping this process meanwhile (an agent's ask needs the window) loses only the star.
    static func close(_ answer: [String: Any]?, draft: String?, send: @escaping ([String: Any]?) -> Void) {
        guard waiting, var row = answer else { send(answer); return }
        closed = true
        if let path = draft { Card.saveDraft(["notes": [row]], to: path) }
        whenSettled = { result in
            if result == "starred" { row["starred"] = true }
            send(row)
        }
    }

    // Each live picker owns one panel. Only its top-level page can use the draft channel.
    static func clicked(_ mode: String, attempt: Int) {
        guard CommandLine.arguments.dropFirst().first == "show",
              ProcessInfo.processInfo.environment["GHOST_FEEDBACK_TEST"] != "1",
              let page = NSApp.windows.compactMap({ $0.contentView as? WKWebView }).first else { return }
        begin(attempt)
        DispatchQueue.global(qos: .userInitiated).async {
            let result = act(mode, closed: { DispatchQueue.main.sync { closed || current != attempt } }, run: execute)
            DispatchQueue.main.async {
                guard current == attempt else { return }
                settle(result, attempt: attempt)
                page.evaluateJavaScript("window.GHOST.starResult('\(result)',\(attempt))", completionHandler: nil)
            }
        }
    }
}

/// A card window (lane 14): one solid window sized by what it shows, docked top right of the main display. The page it draws is
/// window/card.html (ghost/cards.py fills it in); this file is the logic around it, with no window and no WebKit, so the tests can run it:
/// where the window sits, which keys answer what, what the page may navigate to, and the one JSON line it prints.
struct CardSpec {
    var kind: String
    var size: String            // small | medium | large
    var width: CGFloat          // the window's width in points (narrowed to fit a smaller screen)
    var count: Int              // how many choices
    var keys: [String: Int]     // "1".."4", "return" -> the choice (screen order, 0 = the left one)
    var html: String
    var draft: String? = nil    // a run review: the file its unsent notes are written to (ghost/fork.py names it; the page never does)

    struct Bad: Error, CustomStringConvertible { let description: String }

    /// The moment's "card" block, or nil when the moment is a plain picker (no "card" key).
    static func parse(_ obj: [String: Any]) throws -> CardSpec? {
        guard let c = obj["card"] else { return nil }
        guard let d = c as? [String: Any] else { throw Bad(description: "card must be an object") }
        guard let size = d["size"] as? String, ["small", "medium", "large"].contains(size) else { throw Bad(description: "card size must be small, medium or large") }
        guard let html = d["html"] as? String, !html.isEmpty else { throw Bad(description: "card has no html") }
        let choices = (d["choices"] as? [Any]) ?? []
        guard (1...Card.maxChoices).contains(choices.count) else { throw Bad(description: "a card has 1 to \(Card.maxChoices) choices") }
        var keys: [String: Int] = [:]
        for (k, v) in (d["keys"] as? [String: Any]) ?? [:] {
            if let i = v as? Int, (0..<choices.count).contains(i), Card.keyNames.contains(k) { keys[k] = i }
        }
        let width = CGFloat((d["width"] as? Double) ?? Double((d["width"] as? Int) ?? Card.defaultWidth[size]!))
        return CardSpec(kind: (d["kind"] as? String) ?? "", size: size, width: width, count: choices.count, keys: keys, html: html, draft: d["draft_file"] as? String)
    }
}

/// What the card page may navigate to: the one page loadHTMLString puts in it, once, and the builds a taste card writes into its own
/// frames (about:srcdoc). Never a link, a reload or a form, and after the first load never a script or a meta refresh either.
struct CardNavigation {
    private var loaded = false

    /// other = WebKit's ".other": the program's own load, but also a script's or a meta refresh's.
    mutating func allows(mainFrame: Bool, other: Bool, url: String) -> Bool {
        guard other else { return false }
        if !mainFrame { return url == "about:srcdoc" || url == "about:blank" }
        if loaded { return false }
        loaded = true
        return true
    }
}

/// Who has the keyboard (lane 19, redone in lane 19b). Hover + key works with no click, and the person never answers a card by typing
/// somewhere else. No window in here, so the logic tests can run it; the live window asks it on every tick (CardWindow.swift).
///
/// The card TAKES the keyboard only when all of this is true:
///   - it is on screen and the mouse is on the card (not its margin);
///   - the mouse MOVED on the card after the last key press anywhere (a card that appears under a resting mouse, or a mouse left
///     lying on it while the person types on, takes nothing);
///   - no key was pressed anywhere for `quiet` seconds (a brush of the trackpad mid-word takes nothing).
/// A click on the card takes it at once: a click is always meant.
/// The card GIVES the keyboard back as soon as the mouse is off it, unless a note line is open (mid-note the keys stay, or the rest of
/// the note would be typed into another app); then it goes back when the line closes.
struct KeyFocus {
    static let quiet = 1.0                     // seconds with no key pressed anywhere before a hover may take the keyboard

    enum Step: Equatable { case none, take, give }

    private(set) var holding = false           // the card has the keyboard
    private var movedOnCard: Double? = nil     // when the mouse last moved on the card; nil = not since it came on

    /// One look, 60 times a second. now = a steady clock in seconds; moved = the mouse is somewhere else than at the last look;
    /// secondsSinceKey = since the last key press anywhere (the system's count); isKey = the window still has the keyboard.
    mutating func step(now: Double, onScreen: Bool, inside: Bool, moved: Bool, secondsSinceKey: Double, noteOpen: Bool, isKey: Bool) -> Step {
        guard onScreen else { return .none }
        if !inside { movedOnCard = nil } else if moved { movedOnCard = now }
        if holding {
            // taken away from outside (a click into another app, an app switch): the page must stop listening, and only a new move
            // of the mouse on the card takes it again
            if !isKey { holding = false; movedOnCard = nil; return .give }
            if !inside && !noteOpen { holding = false; return .give }
            return .none
        }
        guard inside, let at = movedOnCard, secondsSinceKey >= KeyFocus.quiet, now - at < secondsSinceKey else { return .none }
        holding = true
        return .take
    }

    /// A click on the card.
    mutating func click(onScreen: Bool) -> Step {
        guard onScreen, !holding else { return .none }
        holding = true
        return .take
    }

    /// Lane 22b: did a key go down since the last look? `since` = seconds since the last key press anywhere now, `last` = at the last
    /// look (60 looks a second, so a fresh press reads under a tick and below what the clock said a tick ago).
    static func pressed(since: Double, last: Double) -> Bool { since <= min(last, 1.0 / 60) }

    /// Lane 22b (test D, item 8: "clicking Open worked, the O key did not"): he reached for the card and pressed a key, and the key went to
    /// another app because the card did not have the keyboard yet (the rules above held it back: under a second since his last key).
    /// The page then shows a small hint saying how to give the card its keys, instead of nothing. Only a key within `reach` seconds of
    /// the mouse arriving on the card counts, and only once per card (`said`): a mouse resting on the card while he types in another
    /// app never flashes it. arrivedAgo = seconds since the mouse moved onto the card (nil: it is not on it, or never moved there).
    /// Read BEFORE this look's step (a key pressed while the card held the keyboard reached the card).
    static let reach = 1.5
    func missed(inside: Bool, pressed: Bool, arrivedAgo: Double?, said: Bool) -> Bool {
        guard inside, pressed, !holding, !said, let ago = arrivedAgo else { return false }
        return ago >= 0 && ago <= KeyFocus.reach
    }
}

/// Lane 22b (test D, item 9): the card sat above everything (level .screenSaver, all spaces) and a big card is about 81% of his
/// 3440 pt screen, so the page he opened from it was hidden under it. Now, when he opens a page from a card, the card steps aside, by
/// GHOST_CARD_ASIDE (his call after he has seen it):
///   strip (the default)  a compact strip at the bottom edge of the screen, on the side away from the browser window, still showing the
///                        question and the answer keys; back to full size when he hovers it or presses a card key
///   stay                 as before: it does not move
/// (Review round 2: a "hide" mode was taken out. It kept the card's whole frame, only see-through, so the first move of the mouse onto
/// the page he opened, which a big card mostly covers, brought the card straight back over it: a mode that undid itself.)
enum CardAside {
    enum Mode: String { case strip, stay }

    static func setting(_ env: [String: String]) -> String { (env["GHOST_CARD_ASIDE"] ?? "").trimmingCharacters(in: .whitespaces).lowercased() }

    /// Any value but stay (unset, unknown, or the old "hide") is strip.
    static func mode(_ env: [String: String]) -> Mode { Mode(rawValue: setting(env)) ?? .strip }

    /// The one log line for a value that is not a setting (said once, when the card window starts), or nil.
    static func unknown(_ env: [String: String]) -> String? {
        let v = setting(env)
        return v.isEmpty || Mode(rawValue: v) != nil ? nil
            : "GHOST_CARD_ASIDE=\(v) is not a setting (strip or stay): the card steps aside as a strip"
    }

    static let pageStart = CGSize(width: 400, height: 300)     // the top-left of the browser window, where a page starts: kept clear

    /// The strip's window (with the card margin), in display points with a top-left origin: `edge` above the bottom of the visible
    /// screen, on the left when the browser window's middle is right of the screen's middle, else on the right (where the card docks;
    /// also when the browser is not known). When that spot would cover where the page starts (a browser window low on the screen), the
    /// next spot that does not: the other side of the bottom edge, then the top edge.
    static func stripFrame(visible: CGRect, browser: CGRect?, width: CGFloat, height: CGFloat) -> CGRect {
        let w = min(width, max(200, visible.width - 2 * Card.edge))
        let h = min(height, max(48, visible.height - 2 * Card.edge))
        let leftX = visible.minX + Card.edge, rightX = visible.maxX - Card.edge - w
        let left = browser.map { $0.width > 0 && $0.midX > visible.midX } ?? false
        var spots: [CGRect] = []
        for y in [visible.maxY - Card.edge - h, visible.minY + Card.edge] {
            for x in left ? [leftX, rightX] : [rightX, leftX] { spots.append(CGRect(x: x, y: y, width: w, height: h)) }
        }
        var pick = spots[0]
        if let b = browser, b.width > 0, b.height > 0 {
            let start = CGRect(x: b.minX, y: b.minY, width: min(pageStart.width, b.width), height: min(pageStart.height, b.height))
            let covered: (CGRect) -> CGFloat = { let i = $0.intersection(start); return i.isNull ? 0 : i.width * i.height }
            pick = spots.first { covered($0) == 0 } ?? spots.min { covered($0) < covered($1) }!
        }
        return pick.insetBy(dx: -Card.margin, dy: -Card.margin)
    }
}

enum Card {
    static let defaultWidth: [String: Int] = ["small": 476, "medium": 1240, "large": 2780]
    static let margin: CGFloat = 48           // room around the window for its shadow and its arrival (the page's --m); clicks pass through it
    static let edge: CGFloat = 20             // the window's gap to the screen edge and to the menu bar (the approved pictures)
    static let leaveMs = 180.0                // the exit animation (card.html .leave)

    static let keyNames: Set<String> = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "return"]         // may answer a choice (5 to 9: a show card)
    static let answerKeys: Set<String> = keyNames.union(["space", "escape", "n", "d", "left", "right", "m", "f"])   // may come back in the answer
    static let maxChoices = 12                                                                            // lane 19p: a show card, 2 to 12 options

    /// The page's unsent notes, written whole to the card's draft file (atomically: a crash leaves the last good one). Anything that
    /// cannot be written leaves the file as it is.
    static func saveDraft(_ message: [String: Any], to path: String) {
        if let mode = message["star"] as? String, let attempt = message["attempt"] as? Int,
           URL(fileURLWithPath: path).lastPathComponent == "feedback.json" {
            FeedbackStar.clicked(mode, attempt: attempt)
            return
        }
        guard let notes = message["notes"] as? [Any], JSONSerialization.isValidJSONObject(notes),
              let data = try? JSONSerialization.data(withJSONObject: ["notes": notes]) else { return }
        try? data.write(to: URL(fileURLWithPath: path), options: .atomic)
    }

    /// The window (card plus its margin), in display points with a top-left origin. visible = the main display minus the menu bar and the
    /// Dock. The card docks top right, `edge` from the right and from the top; it is narrowed and shortened to fit, never off screen.
    static func frame(visible: CGRect, width: CGFloat, height: CGFloat) -> CGRect {
        let w = min(width, max(200, visible.width - 2 * edge))
        let h = min(height, max(120, visible.height - 2 * edge))
        let card = CGRect(x: visible.maxX - edge - w, y: visible.minY + edge, width: w, height: h)
        return card.insetBy(dx: -margin, dy: -margin)
    }

    /// The card inside its window frame.
    static func cardRect(window: CGRect) -> CGRect { window.insetBy(dx: margin, dy: margin) }

    /// The ONE JSON line, from the page's answer. Same field names as the picker's (Output.build): pick_id, project, chosen (screen order),
    /// none, ms_to_pick, hover_order, shown_at, signals, display; plus "key" when a key answered it, "later" for Later, and "notes"
    /// for the pins of a run review.
    static func output(pickId: String, project: String, answer: [String: Any]?, shownAt: String, display: CGSize, card: CGRect,
                       timedOut: Bool, msOpen: Double, count: Int) -> [String: Any] {
        let a = answer ?? [:]
        var chosen: Int? = nil
        if !timedOut, let c = a["chosen"] as? Int, (0..<count).contains(c) { chosen = c }
        let later = !timedOut && chosen == nil && (a["later"] as? Bool) == true
        var o: [String: Any] = [
            "pick_id": pickId, "project": project,
            "chosen": chosen.map { $0 as Any } ?? NSNull(),
            "none": chosen == nil && !later,
            "ms_to_pick": (a["ms_to_pick"] as? Int) ?? Int(msOpen.rounded()),
            "hover_order": (a["hover_order"] as? [Int] ?? []).filter { (0..<count).contains($0) },
            "shown_at": shownAt,
            "signals": (a["signals"] as? [String: Any]) ?? [:],
            "display": ["w": Int(display.width), "h": Int(display.height),
                        "cards": [[Int(card.minX), Int(card.minY), Int(card.width), Int(card.height)]]] as [String: Any],
        ]
        if timedOut { o["timed_out"] = true }
        if later { o["later"] = true }
        if !timedOut, let result = a["feedback"] as? String, ["sent", "never", "later", "closed", "failed"].contains(result) {
            o["feedback"] = result
            o["preview"] = a["preview"] as? String
            if a["starred"] as? Bool == true { o["starred"] = true }
        }
        if !timedOut, let k = a["key"] as? String, answerKeys.contains(k) { o["key"] = k }
        // lane 18: "This is it" / "Yes, I'm done" on the big window, and the note line (Tab) the big window and the loop-back card carry
        if !timedOut, chosen == nil, !later, (a["done"] as? Bool) == true { o["done"] = true }
        // lane 19p: "More like this" / "Push it further" on a show card, always with the card it is about
        if !timedOut, chosen != nil, let s = a["show_action"] as? String, ["more", "further"].contains(s) { o["show_action"] = s }
        if !timedOut, let n = a["note"] as? String {
            let t = String(n.trimmingCharacters(in: .whitespacesAndNewlines).prefix(2000))
            if !t.isEmpty {
                o["note"] = t
                // lane 22b: how long the note took (card.html: from the note line first opening to the answer), as the picker's
                // Output.build sends it; only with a note that was sent
                if let ms = a["ms_to_note"] as? Int, ms >= 0 { o["ms_to_note"] = ms }
            }
        }
        // lane 16b: the notes pinned on a run review. Checked by the reader (ghost/review.py). A list that cannot be written is said so,
        // never left out: an answer with its notes missing would read as an approval.
        if !timedOut, chosen != nil, let n = a["notes"] {
            if let list = n as? [Any], JSONSerialization.isValidJSONObject(list) {
                if !list.isEmpty { o["notes"] = list }
            } else {
                o["notes"] = "unreadable"
            }
        }
        return o
    }
}
