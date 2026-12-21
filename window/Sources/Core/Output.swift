import CoreGraphics
import Foundation

/// The ONE JSON object printed on stdout. Field names match live/picklog.py (ms_to_pick, hover_order,
/// shown_at, signals.dwell_ms ...), with `chosen` (null for none) and `none` added.
enum Output {
    static func build(moment: Moment, chosen: Int?, msToPick: Double, shownAt: String,
                      tracker: Tracker, display: CGSize, timedOut: Bool = false,
                      note: String? = nil, msToNote: Double = 0,
                      noteOpens: Int = 0, noteCancels: Int = 0, done: Bool = false, later: Bool = false) -> [String: Any] {
        var o: [String: Any] = [
            "pick_id": moment.pickId,
            "project": moment.project,
            "chosen": chosen.map { $0 as Any } ?? NSNull(),
            "none": chosen == nil,
            "ms_to_pick": Int(msToPick.rounded()),
            "hover_order": tracker.hoverOrder,
            "shown_at": shownAt,
            "signals": tracker.signals(msToPick: msToPick),
            "display": [
                "w": Int(display.width), "h": Int(display.height),
                "cards": tracker.cards.map { [Int($0.minX), Int($0.minY), Int($0.width), Int($0.height)] },
            ] as [String: Any],
        ]
        if timedOut { o["timed_out"] = true }      // only present when --timeout ended the window
        if done && chosen == nil && !timedOut {     // "This is it": no card, and not "None of these" either
            o["done"] = true
            o["none"] = false
        }
        if later && chosen == nil && !timedOut && !done {   // "Decide later": not an answer at all; the ask comes back
            o["later"] = true
            o["none"] = false
        }
        if !timedOut, chosen != nil, let n = Note.clean(note) {   // both only when something was typed AND sent
            o["note"] = n
            o["ms_to_note"] = Int(msToNote.rounded())    // from the card choice (ms_to_pick) to Return
        }
        if noteOpens > 0 || noteCancels > 0 {      // only with --note (nothing else opens the line), sent or not
            o["note_opens"] = noteOpens
            o["note_cancels"] = noteCancels
        }
        return o
    }

    static func line(_ obj: [String: Any]) -> String {
        let d = try! JSONSerialization.data(withJSONObject: obj, options: [.sortedKeys])
        return String(data: d, encoding: .utf8)!
    }

    static func iso(_ date: Date) -> String {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f.string(from: date)
    }
}
