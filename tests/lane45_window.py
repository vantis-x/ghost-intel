"""Lane 45: the real card window, driven by a test. The program below is built from the window's own sources (everything but its
main.swift) and loads the real card page in the real live window, with a recording panel that is never put on screen. Keys are real
key events sent to that panel; the screen, the browser window, the clock and the opener are given by the test.

  key-test <moment.json> <setup json> <step> ...     -> one JSON line
  steps: take (a click gave the card the keyboard) | key:o | shift:o | held:o | type:<words> | note (open the note line) | esc
         click:after | click:before | wait:<seconds on the window's clock> | aside (wait until the card has stepped aside)
"""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from ghost import cards
from tests.support import REPO, patient

SWIFT = r'''
import AppKit
import WebKit

NSApplication.shared.setActivationPolicy(.prohibited)
func say(_ o: [String: Any]) -> Never {
    print(String(data: try! JSONSerialization.data(withJSONObject: o), encoding: .utf8)!)
    exit(0)
}
func rect(_ v: Any?) -> CGRect? {
    guard let a = v as? [Double], a.count == 4 else { return nil }
    return CGRect(x: a[0], y: a[1], width: a[2], height: a[3])
}
let args = CommandLine.arguments
let raw = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: args[1]))) as! [String: Any]
let setup = try JSONSerialization.jsonObject(with: Data(args[2].utf8)) as! [String: Any]
let spec = try CardSpec.parse(raw)!
let live = CardLive(moment: Moment(pickId: "test", project: "shop", question: "Review", options: []), raw: raw, spec: spec)
let frame = rect(setup["frame"]) ?? CGRect(x: 0, y: 0, width: 1600, height: 1000)
let visible = rect(setup["visible"]) ?? frame
let panel = SpyPanel(contentRect: CGRect(x: 0, y: 0, width: 1336, height: 896),
                     styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
panel.record()
live.panel = panel
var now = 1000.0, lookups = 0
let browserLater = rect(setup["browser_later"])
live.clock = { now }
live.screenRects = { (frame, visible) }
live.mouseLocation = { CGPoint(x: -500, y: -500) }
live.secondsSinceKey = { 10 }
live.browserRect = { _ in lookups += 1; return lookups > 1 && browserLater != nil ? browserLater : rect(setup["browser"]) }
var opened: [String] = []
live.openURL = { opened.append($0.path) }
let web = CardWebView(frame: CGRect(origin: .zero, size: panel.frame.size),
                      configuration: CardLive.configuration(queue: [:], handler: live))
live.web = web
web.autoresizingMask = [.width, .height]
panel.contentView = web
let probe = CardRender(spec: spec, raw: raw, display: frame.size)
web.navigationDelegate = probe
web.loadHTMLString(spec.html, baseURL: URL(string: "file:///ghost-card/card.html?still=1&live=1"))
let wait = (setup["patience"] as? Double) ?? 60
guard probe.pump(until: { probe.loaded && (probe.eval(web, "document.body.dataset.ready") as? String) == "1" }, timeout: wait) else {
    say(["error": "the card page never became ready"])
}
live.appear()
_ = panel.makeFirstResponder(web)
_ = probe.eval(web, "window.keyLog=[]; addEventListener('keydown', e => keyLog.push(e.key), true); true")
func topLeft(_ r: CGRect) -> [Double] {
    [Double(r.minX - frame.minX), Double(frame.maxY - r.maxY), Double(r.width), Double(r.height)]
}
let full = topLeft(live.cardOnScreen)
var keys = 0
/// Everything sent so far has been handled: the page saw every key, and what it told the window has arrived.
func settle() {
    _ = probe.pump(until: { ((probe.eval(web, "window.keyLog.length") as? Int) ?? 0) >= keys }, timeout: wait)
    _ = probe.eval(web, "1")
}
let codes: [Character: UInt16] = ["o": 31, "t": 17, "n": 45, " ": 49, "k": 40, "b": 11, "u": 32, "l": 37, "d": 2, "e": 14, "r": 15, "\u{1b}": 53]
func press(_ ch: Character, shift: Bool = false, held: Bool = false) {
    let s = shift ? String(ch).uppercased() : String(ch)
    for (type, again) in [(NSEvent.EventType.keyDown, false), (.keyDown, true), (.keyUp, false)] where again == false || held {
        let e = NSEvent.keyEvent(with: type, location: .zero, modifierFlags: shift ? [.shift] : [],
                                 timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: panel.windowNumber, context: nil,
                                 characters: s, charactersIgnoringModifiers: s, isARepeat: again, keyCode: codes[ch] ?? 0)!
        panel.sendEvent(e)
        if type == .keyDown { keys += 1 }
    }
}
for step in args.dropFirst(3) {
    let p = step.split(separator: ":", maxSplits: 1).map(String.init)
    let arg = p.count > 1 ? p[1] : ""
    switch p[0] {
    case "take": live.clicked()
    case "key": press(Character(arg))
    case "shift": press(Character(arg), shift: true)
    case "held": press(Character(arg), held: true)
    case "type": arg.forEach { press($0) }
    case "esc": press("\u{1b}")
    case "note": _ = probe.eval(web, "document.querySelector('[data-note-open]').click(); true")
    case "click": _ = probe.eval(web, "document.querySelector('[data-open-url=\(arg)]').click(); true")
    case "wait": settle(); now += Double(arg)!
    case "aside":
        settle()
        let need = browserLater == nil ? 1 : 2
        _ = probe.pump(until: { live.asideOn && lookups >= need && (probe.eval(web, "!!document.querySelector('[data-strip]')") as? Bool) == true
                                && topLeft(live.cardOnScreen) != full }, timeout: wait)
        settle()
    default: say(["error": "unknown step \(step)"])
    }
}
settle()
let page = probe.eval(web, """
    JSON.stringify({note: (document.querySelector('[data-gnote-in]') || {}).value || '',
      hint: (document.querySelector('[data-key-hint].on') || {}).textContent || '',
      answers: (window.__ghostSpy || []).filter(m => m.type === 'answer').length,
      strip: [...document.querySelectorAll('[data-strip] .btn')].map(b => b.textContent.trim()),
      strip_title: (document.querySelector('[data-strip] .stitle') || {}).textContent || ''})
    """) as? String ?? "{}"
say(["opened": opened, "aside": live.asideOn, "full": full, "card": topLeft(live.cardOnScreen), "visible": panel.isVisible,
     "lookups": lookups, "page": try! JSONSerialization.jsonObject(with: Data(page.utf8))])
'''

def program(folder):
    """Build the test program into folder. -> its path."""
    folder = Path(folder)
    source = folder / "main.swift"
    source.write_text(SWIFT, encoding="utf-8")
    root = Path(REPO) / "window" / "Sources"
    sources = sorted(root.glob("Core/*.swift")) + sorted(p for p in root.glob("App/*.swift") if p.name != "main.swift")
    out = folder / "lane45-window"
    build = subprocess.run(["swiftc", "-j", "1", "-swift-version", "5", *map(str, sources), str(source),
                            "-framework", "AppKit", "-framework", "WebKit", "-o", str(out)],
                           capture_output=True, text=True, timeout=patient(300))
    if build.returncode != 0:
        raise AssertionError("The lane 45 window test program did not build. Fix the Swift error below (a name the program uses "
                             "in window/Sources changed, or tests/lane45_window.py is out of date):\n" + build.stderr[-3000:])
    return str(out)


class Built:
    """Mix-in: the test program is built once for the class, in a folder of its own."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.built = tempfile.mkdtemp(prefix="ghost-lane45-")
        cls.addClassCleanup(shutil.rmtree, cls.built, True)
        cls.bin = program(cls.built)


def moment(folder, png, targets=("after",)):
    """A loop-back card that can open a real local page for each target. -> (moment file, {target: page path})."""
    folder = Path(folder)
    pages = {}
    for t in targets:
        pages[t] = str(folder / ("%s.html" % t))
        Path(pages[t]).write_text("<html><body>%s</body></html>" % t, encoding="utf-8")
    card = cards.build("loopback", "Review the result", "shop", after=png)
    card["details"]["open"] = dict(pages)
    path = folder / "moment.json"
    path.write_text(json.dumps({"card": cards.window_card(card, [0, 1])}), encoding="utf-8")
    return str(path), pages


def run(binary, moment_file, steps, setup=None, env=None):
    """Run the steps in the real window. -> what happened."""
    setup = dict(setup or {}, patience=patient(60))
    got = subprocess.run([binary, moment_file, json.dumps(setup), *steps], capture_output=True, text=True, timeout=patient(240), env=env)
    if got.returncode != 0 or not got.stdout.strip():
        raise AssertionError("The window test program stopped (exit %s). Its output:\n%s" % (got.returncode, got.stdout + got.stderr))
    out = json.loads(got.stdout.strip().splitlines()[-1])
    if out.get("error"):
        raise AssertionError("The card window could not be tested: %s. The card page must load in a web view that is never on "
                             "screen (window/Sources/App/CardWindow.swift CardLive.configuration)." % out["error"])
    if out.get("visible"):
        raise AssertionError("The test panel was put on screen: tests must never show a window")
    return out
