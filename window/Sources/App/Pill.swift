import AppKit
import Foundation

/// Lane 20b: the waiting pill. A card that timed out waits in the later list instead of holding the build; while any wait, this small
/// quiet pill sits at the top right of the screen ("3 waiting"). A click runs the command in the waiting file (`ghost-fork waiting
/// --open`, which shows them again one after another) and the pill leaves. No sound, never the keyboard, never the front app.
///   ghost pill --waiting <cache>/waiting.json          (ghost/window.py start_pill writes the file and starts it)
///   ghost pill-render --count 3 --out pill.png [--size 1440x900] [--theme dark|light]      (offscreen, for pictures and tests)
/// One pill at a time: it holds an flock on pill.lock next to the waiting file. It reads the file every second, leaves when the count
/// is 0, and hides while a card is on screen (the picker lock is held), so it never sits on top of a card.
enum Pill {
    static let size = CGSize(width: 128, height: 34)
    static let gap: CGFloat = 14

    static func text(_ n: Int) -> String { "\(n) waiting" }

    /// Where it sits: the top right of the visible screen (below the menu bar), in Cocoa coordinates.
    static func frame(visible: CGRect, count: Int) -> CGRect {
        let w = width(count)
        return CGRect(x: visible.maxX - w - gap, y: visible.maxY - size.height - gap, width: w, height: size.height)
    }

    static func width(_ n: Int) -> CGFloat {
        let t = NSAttributedString(string: text(n), attributes: [.font: NSFont.systemFont(ofSize: 13, weight: .semibold)])
        return ceil(t.size().width) + 52
    }

    static func read(_ path: String) -> (count: Int, open: [String], cwd: String?) {
        guard let d = try? Data(contentsOf: URL(fileURLWithPath: path)),
              let o = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] else { return (0, [], nil) }
        return (max(0, (o["count"] as? Int) ?? 0), (o["open"] as? [String]) ?? [], o["cwd"] as? String)
    }

    /// The TRUE count (lane 20b review): runs the file's refresh command (`ghost-fork waiting --refresh`), which rewrites the file
    /// from the real list of waiting cards, then reads it. Waits at most 5 s; a command that cannot run leaves the file as it was.
    static func refresh(_ path: String) -> (count: Int, open: [String], cwd: String?) {
        if let d = try? Data(contentsOf: URL(fileURLWithPath: path)),
           let o = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any],
           let cmd = o["refresh"] as? [String], let exe = cmd.first {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: exe)
            p.arguments = Array(cmd.dropFirst())
            if let c = o["cwd"] as? String { p.currentDirectoryURL = URL(fileURLWithPath: c) }
            p.standardInput = FileHandle.nullDevice
            p.standardOutput = FileHandle.nullDevice
            p.standardError = FileHandle.nullDevice
            if (try? p.run()) != nil {
                let end = Date().addingTimeInterval(5)
                while p.isRunning && Date() < end { usleep(20_000) }
                if p.isRunning { p.terminate() }
            }
        }
        return read(path)
    }

    /// Is a card on screen? (someone holds the picker lock next to the waiting file)
    static func cardUp(_ dir: String) -> Bool {
        let fd = open((dir as NSString).appendingPathComponent("picker.lock"), O_CREAT | O_RDWR, 0o600)
        guard fd >= 0 else { return false }
        defer { close(fd) }
        if flock(fd, LOCK_EX | LOCK_NB) != 0 { return true }
        flock(fd, LOCK_UN)
        return false
    }
}

/// The pill's look: a dark rounded capsule, a small accent dot, "3 waiting".
final class PillView: NSView {
    var count = 0 { didSet { needsDisplay = true } }
    var light = false
    var hot = false { didSet { needsDisplay = true } }
    var onClick: (() -> Void)?

    override func draw(_ dirtyRect: NSRect) {
        let r = bounds.insetBy(dx: 1, dy: 1)
        let path = NSBezierPath(roundedRect: r, xRadius: r.height / 2, yRadius: r.height / 2)
        (light ? NSColor(white: 1, alpha: hot ? 1 : 0.96) : NSColor(calibratedRed: 0.11, green: 0.11, blue: 0.12, alpha: hot ? 0.98 : 0.92)).setFill()
        path.fill()
        (light ? NSColor(white: 0, alpha: 0.12) : NSColor(white: 1, alpha: 0.14)).setStroke()
        path.lineWidth = 1
        path.stroke()
        let dot = NSBezierPath(ovalIn: CGRect(x: 16, y: bounds.midY - 3.5, width: 7, height: 7))
        NSColor(calibratedRed: 0x37 / 255.0, green: 0x83 / 255.0, blue: 0xf0 / 255.0, alpha: 1).setFill()   // the accent, signal blue
        dot.fill()
        let t = NSAttributedString(string: Pill.text(count), attributes: [
            .font: NSFont.systemFont(ofSize: 13, weight: .semibold),
            .foregroundColor: light ? NSColor(white: 0.1, alpha: 1) : NSColor(white: 0.95, alpha: 1)])
        let sz = t.size()
        t.draw(at: CGPoint(x: 32, y: bounds.midY - sz.height / 2))
    }

    override func mouseDown(with event: NSEvent) { onClick?() }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func updateTrackingAreas() {
        trackingAreas.forEach(removeTrackingArea)
        addTrackingArea(NSTrackingArea(rect: bounds, options: [.mouseEnteredAndExited, .activeAlways, .inVisibleRect], owner: self))
    }
    override func mouseEntered(with event: NSEvent) { hot = true }
    override func mouseExited(with event: NSEvent) { hot = false }
}

final class PillLive {
    let file: String
    var panel: NSPanel!
    let view = PillView()
    var lockFd: Int32 = -1

    init(file: String) { self.file = file }

    func run() {
        let dir = (file as NSString).deletingLastPathComponent
        lockFd = open((dir as NSString).appendingPathComponent("pill.lock"), O_CREAT | O_RDWR, 0o600)
        guard lockFd >= 0, flock(lockFd, LOCK_EX | LOCK_NB) == 0 else { exit(0) }     // one pill is already up
        let first = Pill.refresh(file)                            // the true count before it shows
        guard first.count > 0 else { exit(0) }
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)                       // no Dock icon, never the front app
        let visible = (NSScreen.main ?? NSScreen.screens[0]).visibleFrame
        panel = NSPanel(contentRect: Pill.frame(visible: visible, count: first.count), styleMask: [.borderless, .nonactivatingPanel],
                        backing: .buffered, defer: false)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.level = .floating
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        panel.hidesOnDeactivate = false
        view.frame = CGRect(origin: .zero, size: panel.frame.size)
        view.count = first.count
        view.onClick = { [weak self] in self?.clicked() }
        panel.contentView = view
        panel.orderFrontRegardless()
        Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in self?.tick(dir: dir) }
        app.run()
    }

    var ticks = 0
    func tick(dir: String) {
        ticks += 1
        let w = ticks % 15 == 0 ? Pill.refresh(file) : Pill.read(file)   // and every 15 s, so a stale file never keeps it up
        if w.count == 0 { exit(0) }
        if w.count != view.count {
            view.count = w.count
            let visible = (NSScreen.main ?? NSScreen.screens[0]).visibleFrame
            panel.setFrame(Pill.frame(visible: visible, count: w.count), display: true)
            view.frame = CGRect(origin: .zero, size: panel.frame.size)
        }
        if Pill.cardUp(dir) { if panel.isVisible { panel.orderOut(nil) } }       // never on top of a card
        else if !panel.isVisible { panel.orderFrontRegardless() }
    }

    func clicked() {
        let w = Pill.refresh(file)                                // the true count before it acts: nothing behind it = it just leaves
        if w.count > 0, let exe = w.open.first {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: exe)
            p.arguments = Array(w.open.dropFirst())
            if let c = w.cwd { p.currentDirectoryURL = URL(fileURLWithPath: c) }
            p.standardInput = FileHandle.nullDevice
            p.standardOutput = FileHandle.nullDevice
            p.standardError = FileHandle.nullDevice
            try? p.run()
        }
        panel.orderOut(nil)
        exit(0)                                                    // `waiting --open` puts a new pill up if cards still wait afterwards
    }
}

/// `ghost pill-render`: the pill drawn OFFSCREEN on a plain desk the size of the screen, where the live one sits. No window is ordered in.
func pillRender(count: Int, out: String, display: CGSize, light: Bool) throws {
    NSApplication.shared.setActivationPolicy(.prohibited)
    let menu: CGFloat = 40
    let visibleTL = CGRect(x: 0, y: menu, width: display.width, height: display.height - menu)    // top-left origin
    let w = Pill.width(count)
    let r = CGRect(x: visibleTL.maxX - w - Pill.gap, y: visibleTL.minY + Pill.gap, width: w, height: Pill.size.height)
    let scale: CGFloat = 2
    let W = Int(display.width * scale), H = Int(display.height * scale)
    guard let ctx = CGContext(data: nil, width: W, height: H, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { throw CardSpec.Bad(description: "cannot make bitmap") }
    ctx.scaleBy(x: scale, y: scale)
    let gc = NSGraphicsContext(cgContext: ctx, flipped: false)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = gc
    (light ? NSColor(white: 0.91, alpha: 1) : NSColor(calibratedRed: 0.10, green: 0.10, blue: 0.11, alpha: 1)).setFill()
    CGRect(origin: .zero, size: display).fill()
    (light ? NSColor(white: 0.94, alpha: 1) : NSColor(calibratedRed: 0.08, green: 0.08, blue: 0.09, alpha: 1)).setFill()
    CGRect(x: 0, y: display.height - menu, width: display.width, height: menu).fill()
    let v = PillView(frame: CGRect(origin: .zero, size: r.size))
    v.count = count
    v.light = light
    ctx.saveGState()
    ctx.translateBy(x: r.minX, y: display.height - r.maxY)                    // Cocoa: y up
    v.draw(v.bounds)
    ctx.restoreGState()
    NSGraphicsContext.restoreGraphicsState()
    guard let cg = ctx.makeImage(), let png = NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:]) else {
        throw CardSpec.Bad(description: "cannot encode png")
    }
    try png.write(to: URL(fileURLWithPath: out))
    FileHandle.standardError.write(Data("pill \(Int(r.minX)) \(Int(r.minY)) \(Int(r.width)) \(Int(r.height))\n".utf8))
}
