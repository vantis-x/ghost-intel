import json
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import skipUnless

from ghost import cards
from tests.support import REPO, patient
from tests.test_cards import CardBase


SWIFT = r'''
import AppKit
import WebKit

NSApplication.shared.setActivationPolicy(.prohibited)
let file = URL(fileURLWithPath: CommandLine.arguments[1])
let mode = CommandLine.arguments[2]
let raw = try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as! [String: Any]
let spec = try CardSpec.parse(raw)!
let moment = Moment(pickId: "test", project: "shop", question: "Review", options: [])
let live = CardLive(moment: moment, raw: raw, spec: spec)
let display = CGRect(x: 0, y: 0, width: 1600, height: 1000)
let panel = SpyPanel(contentRect: CGRect(x: 0, y: 0, width: 1336, height: 896),
                     styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
panel.record()
live.panel = panel
live.screenRects = { (display, display) }
live.mouseLocation = { CGPoint(x: 1000, y: 700) }
live.secondsSinceKey = { 10 }
live.browserRect = { _ in nil }
var opened: [String] = []
live.openURL = { opened.append($0.path) }
let config = CardLive.configuration(queue: [:], handler: live)
let web = CardWebView(frame: CGRect(origin: .zero, size: panel.frame.size), configuration: config)
live.web = web
web.autoresizingMask = [.width, .height]
panel.contentView = web
let probe = CardRender(spec: spec, raw: raw, display: display.size)
web.navigationDelegate = probe
web.loadHTMLString(spec.html, baseURL: URL(string: "file:///ghost-card/card.html?still=1&live=1"))
guard probe.pump(until: { probe.loaded && (probe.eval(web, "document.body.dataset.ready") as? String) == "1" }, timeout: 20) else {
    throw CardSpec.Bad(description: "The card did not become ready")
}
live.appear()
live.clicked()
guard panel.makeFirstResponder(web) else { throw CardSpec.Bad(description: "The card could not receive keys") }
_ = probe.eval(web, "window.keyLog=[]; window.__ghostSpy=[]; window.addEventListener('keydown', e => keyLog.push([e.key,e.isTrusted,e.target.tagName,e.repeat]),true); true")
if mode == "note" {
    _ = probe.eval(web, "document.querySelector('[data-note-open]').click(); document.querySelector('[data-gnote-in]').value='Keep this'; true")
}
let focused = probe.eval(web, "document.activeElement.tagName") as? String ?? ""
if mode == "click" {
    _ = probe.eval(web, "document.querySelector('[data-open-url=after]').click(); true")
} else {
    for _ in 0..<(mode == "twice" ? 2 : 1) {
        for type in [NSEvent.EventType.keyDown, .keyUp] {
            let event = NSEvent.keyEvent(with: type, location: .zero, modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: panel.windowNumber,
                context: nil, characters: "o", charactersIgnoringModifiers: "o", isARepeat: false, keyCode: 31)!
            panel.sendEvent(event)
        }
    }
}
_ = probe.pump(until: { false }, timeout: 0.75)
let events = probe.eval(web, "window.keyLog") as? [[Any]] ?? []
let answers = probe.eval(web, "window.__ghostSpy.filter(m=>m.type==='answer').length") as? Int ?? -1
let note = probe.eval(web, "document.querySelector('[data-gnote-in]').value") as? String ?? ""
let result: [String: Any] = ["opened": opened, "events": events, "focused": focused,
                             "answers": answers, "note": note, "visible": panel.isVisible]
print(String(data: try JSONSerialization.data(withJSONObject: result), encoding: .utf8)!)
'''


@skipUnless(sys.platform == 'darwin' and shutil.which('swiftc'), 'Requires the native macOS card window')
class TestOpenNativeKey(CardBase):
    def test_native_o_matches_click_with_note_focus_and_rapid_presses(self):
        folder = Path(self.tmp)
        target = folder / 'result.html'
        target.write_text('<html><body>Result</body></html>', encoding='utf-8')
        card = cards.build('loopback', 'Review the result', 'shop', after=self.png)
        card['details']['open'] = {'after': str(target)}
        fixture = folder / 'moment.json'
        fixture.write_text(json.dumps({'card': cards.window_card(card, [0, 1])}), encoding='utf-8')
        source = folder / 'main.swift'
        source.write_text(SWIFT, encoding='utf-8')
        root = Path(REPO) / 'window' / 'Sources'
        sources = sorted(root.glob('Core/*.swift')) + sorted(p for p in root.glob('App/*.swift') if p.name != 'main.swift')
        binary = folder / 'key-test'
        build = subprocess.run(['swiftc', '-j', '1', '-swift-version', '5', *map(str, sources), str(source),
                                '-framework', 'AppKit', '-framework', 'WebKit', '-o', str(binary)],
                               capture_output=True, text=True, timeout=patient(180))
        self.assertEqual(build.returncode, 0, build.stderr)

        def exercise(mode):
            run = subprocess.run([str(binary), str(fixture), mode], capture_output=True, text=True, timeout=patient(45))
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            result = json.loads(run.stdout.strip().splitlines()[-1])
            self.assertFalse(result['visible'], 'The test panel must remain offscreen')
            self.assertEqual(result['answers'], 0, 'Opening the site must leave the decision unanswered')
            return result

        clicked = exercise('click')
        self.assertEqual(clicked['opened'], [str(target)])
        for mode, count in [('single', 1), ('note', 1), ('twice', 2)]:
            with self.subTest(mode=mode):
                actual = exercise(mode)
                self.assertEqual(len(actual['events']), count, 'WebKit must receive every native key press')
                self.assertTrue(all(key == 'o' and trusted and not repeat for key, trusted, tag, repeat in actual['events']))
                if mode == 'note':
                    self.assertEqual(actual['focused'], 'INPUT')
                    self.assertEqual(actual['events'][0][2], 'INPUT')
                    self.assertEqual(actual['opened'], [],
                                     'A letter typed in the note line must not open the site: the keydown handler in '
                                     'window/card.html leaves keys alone while the note line has the caret')
                    self.assertEqual(actual['note'], 'Keep thiso',
                                     'O typed in the note line is a letter and stays in the note (window/card.html keydown)')
                    continue
                self.assertEqual(actual['opened'], clicked['opened'],
                                 'The Open key must request the same local site exactly once as the button')
