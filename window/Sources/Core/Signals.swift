import CoreGraphics
import Foundation

/// Turns a stream of mouse samples into the behavior numbers. Same meaning as live/picker.html:
/// - hover only counts after the mouse MOVES (a card that appears under a still mouse is not interest)
/// - dwell is time spent over each card, visits is how many separate times the user entered it
/// - first_move_ms is the first time the mouse moved at all
/// Time (t) is milliseconds since the cards were shown. Coordinates are display points, top-left origin.
final class Tracker {
    static let pathCap = 400
    static let pathMinGapMs = 50.0

    let cards: [CGRect]
    private(set) var dwell: [Double]
    private(set) var visits: [Int]
    private(set) var hoverOrder: [Int] = []
    private(set) var firstHover = -1
    private(set) var firstHoverMs = 0.0
    private(set) var firstMoveMs: Double? = nil
    private(set) var path: [[Int]] = []
    private(set) var over = -1

    private var lastT = 0.0
    private var lastPoint: CGPoint? = nil
    private var pathGap = Tracker.pathMinGapMs
    private var pending: [Int]? = nil

    init(cards: [CGRect]) {
        self.cards = cards
        dwell = Array(repeating: 0, count: cards.count)
        visits = Array(repeating: 0, count: cards.count)
    }

    func sample(t: Double, x: Double, y: Double) {
        let p = CGPoint(x: x, y: y)
        if over >= 0 { dwell[over] += max(0, t - lastT) }
        lastT = t
        let moved = lastPoint.map { $0 != p } ?? false
        let idx = Layout.cardIndex(at: p, cards: cards)
        if idx < 0 {
            over = -1
        } else if moved && idx != over {
            over = idx
            visits[idx] += 1
            if hoverOrder.last != idx { hoverOrder.append(idx) }
            if firstHover < 0 { firstHover = idx; firstHoverMs = t }
        }
        if moved, firstMoveMs == nil { firstMoveMs = t }
        // path: first point, then at most one per gap while moving; the newest point waits in `pending`
        let pt = [Int(t.rounded()), Int(x.rounded()), Int(y.rounded())]
        if path.isEmpty {
            path.append(pt)
        } else if moved {
            if t - Double(path[path.count - 1][0]) >= pathGap { addPath(pt); pending = nil } else { pending = pt }
        }
        lastPoint = p
    }

    private func addPath(_ pt: [Int]) {
        if path.count >= Tracker.pathCap {
            // too long: keep every second point and double the gap, so the WHOLE path stays and the count stays capped
            path = path.enumerated().filter { $0.offset % 2 == 0 }.map { $0.element }
            pathGap *= 2
        }
        path.append(pt)
    }

    /// Close the books at the moment of the click. Returns ms to pick (== t).
    func finish(t: Double, x: Double, y: Double) {
        sample(t: t, x: x, y: y)
        if let p = pending, p[0] > path[path.count - 1][0] { addPath(p) }
        pending = nil
    }

    /// Sampling starts again after the note line was closed: the time spent in it is not hover time over any card.
    func resume(t: Double) { lastT = t }

    func signals(msToPick: Double) -> [String: Any] {
        [
            "dwell_ms": dwell.map { Int($0.rounded()) },
            "visits": visits,
            "first_hover": firstHover,
            "first_hover_ms": Int(firstHoverMs.rounded()),
            "first_move_ms": Int((firstMoveMs ?? msToPick).rounded()),
            "path": path,
        ]
    }
}
