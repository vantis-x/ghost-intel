import CoreGraphics

/// Is the person still at the picker? The live window sets its --touch file's time whenever this says so, and the queue
/// (ghost/window.py) counts a picker untouched for the away limit as "the person is away". Mouse movement, any key press, and an
/// open note field all count as being there: someone slowly typing a note without touching the mouse must never be timed out.
struct Presence {
    static let every: Double = 1          // at most one touch a second
    private var lastMouse: CGPoint? = nil
    private var lastTouch: Double = -.infinity
    private var keyed = false

    /// A key was pressed (in the note field, or any key the window hears).
    mutating func key() { keyed = true }

    /// Called often (the window does it 4 times a second, also while the note field is open). now in seconds.
    /// -> true = touch the file now.
    mutating func step(now: Double, mouse: CGPoint, noteOpen: Bool) -> Bool {
        let moved = lastMouse.map { $0 != mouse } ?? false
        lastMouse = mouse
        let here = moved || keyed || noteOpen
        guard here, now - lastTouch >= Presence.every else { return false }
        keyed = false
        lastTouch = now
        return true
    }
}
