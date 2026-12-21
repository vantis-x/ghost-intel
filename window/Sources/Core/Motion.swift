import CoreGraphics
import Foundation

/// Every timing number for the feel, in one place so it can be tested. Seconds.
/// Rules: motion plays once and stops (nothing loops or idles), only opacity and transform move
/// (plus the card border colour), ease-out with no overshoot, and Reduce Motion cuts to plain fades.
enum Motion {
    static let rise: CGFloat = 8          // entrance: cards start this far lower and rise
    static let stagger = 0.040            // strip, then each card, then the None button, 40 ms apart
    static let entranceDur = 0.200
    static let hoverDur = 0.120
    static let hoverScale: CGFloat = 1.01
    static let othersFade = 0.120         // on a pick: the cards the user did not pick
    static let pickHold = 0.180           // the picked card holds, border full white
    static let pickFade = 0.120           // then it fades
    static let noneFade = 0.140           // None / Esc: everything together
    static let noteDim: Float = 0.25      // note line open: the cards the user did not choose
    static let noteDur = 0.120            // the note field arrives: one fade and a small rise
    static let noteRise: CGFloat = 6
    static func noteEntrance(reduceMotion: Bool) -> Step { Step(delay: 0, duration: noteDur, rise: reduceMotion ? 0 : noteRise) }

    struct Step: Equatable { var delay: Double; var duration: Double; var rise: CGFloat }

    /// strip first, then card 0, 1, ... then the None button.
    static func entrance(cards n: Int, reduceMotion: Bool) -> (strip: Step, cards: [Step], none: Step) {
        let r: CGFloat = reduceMotion ? 0 : rise
        let strip = Step(delay: 0, duration: entranceDur, rise: r)
        let cards = (0..<n).map { Step(delay: stagger * Double($0 + 1), duration: entranceDur, rise: r) }
        let none = Step(delay: stagger * Double(n + 1), duration: entranceDur, rise: 0)
        return (strip, cards, none)
    }

    /// When the last thing is fully in. The pick clock (ms_to_pick, first_move_ms, hover times) starts HERE,
    /// so the entrance never counts as "time the user took to choose".
    static func entranceTotal(cards n: Int) -> Double { stagger * Double(n + 1) + entranceDur }

    /// How long the process stays alive after a pick, only to finish the fade. The JSON is already printed.
    static let pickExitTotal = pickHold + pickFade

    static func hoverScale(reduceMotion: Bool) -> CGFloat { reduceMotion ? 1 : hoverScale }

    /// Room each window needs around its card so the rise and the 1.01 lift are never clipped by the window edge.
    static func padNeeded(cardWidth: CGFloat) -> CGFloat { max(rise, (cardWidth * (hoverScale - 1) / 2).rounded(.up) + 1) }
}
