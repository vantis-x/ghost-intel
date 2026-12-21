import AppKit
import Carbon.HIToolbox

/// A system hot key (Carbon RegisterEventHotKey: no Accessibility or Input Monitoring permission). It steals the key
/// from every app while registered, so it is held only while the cards are up and ALWAYS released: on a pick, on None,
/// on Esc, on a timeout, on a kill signal (ExitGuard), and by the system itself if the process dies without any chance
/// to run code (a crash). `release()` is safe to call any number of times.
final class EscapeHotKey {
    let keyCode: UInt32
    var onPress: (() -> Void)?
    private var ref: EventHotKeyRef?
    private let id: UInt32

    /// One event handler for every held key, told apart by id: Carbon refuses the same handler twice on one target.
    private static var handler: EventHandlerRef?
    private static var held: [UInt32: EscapeHotKey] = [:]
    private static var nextId: UInt32 = 0
    private static let signature = OSType(0x47485354)

    init(keyCode: UInt32 = UInt32(kVK_Escape)) {
        self.keyCode = keyCode
        EscapeHotKey.nextId += 1
        id = EscapeHotKey.nextId
    }
    deinit { release() }

    private static func installHandler() -> Bool {
        if handler != nil { return true }
        var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        let h = InstallEventHandler(GetApplicationEventTarget(), { _, event, _ in
            var hid = EventHotKeyID()
            let r = GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID), nil,
                                      MemoryLayout<EventHotKeyID>.size, nil, &hid)
            guard r == noErr, let key = EscapeHotKey.held[hid.id] else { return OSStatus(eventNotHandledErr) }
            key.onPress?()
            return noErr
        }, 1, &spec, nil, &handler)
        if h != noErr { handler = nil }
        return h == noErr
    }
    private static func dropHandlerIfIdle() {
        if held.isEmpty, let h = handler { RemoveEventHandler(h); handler = nil }
    }

    /// false if the system refused (for example another app already holds the key). The picker then works without it:
    /// the None button (and "Add a note") is always there.
    @discardableResult
    func register() -> Bool {
        if ref != nil { return true }
        guard EscapeHotKey.installHandler() else { return false }
        let r = RegisterEventHotKey(keyCode, 0, EventHotKeyID(signature: EscapeHotKey.signature, id: id),
                                    GetApplicationEventTarget(), 0, &ref)
        if r != noErr {
            ref = nil
            EscapeHotKey.dropHandlerIfIdle()
            return false
        }
        EscapeHotKey.held[id] = self
        return true
    }

    private var refused = false
    private(set) var attempts = 0          // how often hold() asked the system (hotkey-selfcheck reads it)

    /// For a caller that runs every tick: holds or lets go of the key. After the system refuses once it is never
    /// asked again. false only that one time, so the caller can say so once.
    @discardableResult
    func hold(_ want: Bool) -> Bool {
        if !want { release(); return true }
        if refused || ref != nil { return true }
        attempts += 1
        refused = !register()
        return !refused
    }

    func release() {
        if let r = ref {
            UnregisterEventHotKey(r); ref = nil
            EscapeHotKey.held[id] = nil
            // test hook: lets test-hotkey.sh see that a release really happened on a given exit path
            if let path = ProcessInfo.processInfo.environment["GHOST_HK_LOG"], let fh = FileHandle(forWritingAtPath: path) {
                fh.seekToEndOfFile(); fh.write(Data("released\n".utf8)); try? fh.close()
            }
        }
        EscapeHotKey.dropHandlerIfIdle()
    }

    /// Test only (hotkey-selfcheck): sends this process the event a real press would send. No key is typed anywhere.
    func simulatePress() {
        var event: EventRef?
        guard CreateEvent(nil, OSType(kEventClassKeyboard), UInt32(kEventHotKeyPressed), 0, EventAttributes(kEventAttributeNone), &event) == noErr,
              let e = event else { return }
        var hid = EventHotKeyID(signature: EscapeHotKey.signature, id: id)
        SetEventParameter(e, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID), MemoryLayout<EventHotKeyID>.size, &hid)
        SendEventToEventTarget(e, GetApplicationEventTarget())
        ReleaseEvent(e)
    }
}

/// Releases the hot key on every way the process can end that still lets code run: a normal exit, and the kill
/// signals (TERM, INT, HUP). A hard crash or SIGKILL gives no chance to run code, but the system drops a dead
/// process's hot keys itself; `test-hotkey.sh` proves that.
enum ExitGuard {
    static var hotKeys: [EscapeHotKey] = []
    static var sources: [DispatchSourceSignal] = []

    static func releaseAll() { hotKeys.forEach { $0.release() } }

    static func install(_ keys: EscapeHotKey...) {
        hotKeys = keys
        atexit { ExitGuard.releaseAll() }
        for (sig, code) in [(SIGTERM, Int32(143)), (SIGINT, Int32(130)), (SIGHUP, Int32(129))] {
            signal(sig, SIG_IGN)
            let s = DispatchSource.makeSignalSource(signal: sig, queue: .main)
            s.setEventHandler { ExitGuard.releaseAll(); exit(code) }
            s.resume()
            sources.append(s)
        }
    }
}
