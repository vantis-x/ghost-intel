import CoreGraphics

/// What the mouse is over. ONE function for the live window and for `ghost render --mouse`, so the render can show
/// exactly what the window would draw for a given mouse position. (The old live code used -1 for both "no card" and
/// "the None button", so None drew in its hover state whenever the mouse was off the cards.)
enum Hover {
    struct State: Equatable {
        var card: Int      // index of the card under the mouse, or -1 for none
        var none: Bool     // true ONLY while the mouse is over the None button
        var done: Bool = false   // true ONLY while the mouse is over "This is it" (a refine round)
        var later: Bool = false  // true ONLY while the mouse is over "Decide later"
    }

    static func state(at p: CGPoint, cards: [CGRect], none: CGRect, done: CGRect = .zero, later: CGRect = .zero) -> State {
        if none.contains(p) { return State(card: -1, none: true) }
        if done.contains(p) { return State(card: -1, none: false, done: true) }
        if later.contains(p) { return State(card: -1, none: false, later: true) }
        return State(card: Layout.cardIndex(at: p, cards: cards), none: false)
    }
}
