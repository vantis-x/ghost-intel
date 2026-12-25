import AppKit
import WebKit

/// WebKit loads nothing when HOME names a folder that is not there (its helper processes do not start), so the folder is made,
/// private, before any web view is: an agent's shell or a sealed test can hand the window a HOME nobody has made yet.
enum WebHome {
    static func ensure(_ env: [String: String] = ProcessInfo.processInfo.environment) {
        guard let home = env["HOME"], home.hasPrefix("/"), !FileManager.default.fileExists(atPath: home) else { return }
        try? FileManager.default.createDirectory(atPath: home, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
    }
}

/// How a variant's page is loaded. Used by BOTH the live window and `ghost render`, so they cannot drift apart.
/// A card is a picture of a page, never a scrolling page: no scroll bar of any kind, and no wheel scrolling.
enum Page {
    static let css = """
    html,body{overflow:hidden !important;}
    *::-webkit-scrollbar{display:none !important;width:0 !important;height:0 !important;}
    *{scrollbar-width:none !important;}
    """

    /// GHOST_NOSCROLLFIX=1 turns the fix off, only so the render check can be shown failing once.
    static func configuration() -> WKWebViewConfiguration {
        WebHome.ensure()
        let cfg = WKWebViewConfiguration()
        if ProcessInfo.processInfo.environment["GHOST_NOSCROLLFIX"] != nil { return cfg }
        let js = "var s=document.createElement('style');s.textContent=\(jsString(css));document.documentElement.appendChild(s);"
        cfg.userContentController.addUserScript(WKUserScript(source: js, injectionTime: .atDocumentStart, forMainFrameOnly: false))
        return cfg
    }

    private static func jsString(_ s: String) -> String {
        let d = try! JSONSerialization.data(withJSONObject: [s])
        let a = String(data: d, encoding: .utf8)!
        return String(a.dropFirst().dropLast())
    }

    /// Belt and braces for the native side: any NSScrollView WebKit puts inside the web view gets no scrollers.
    static func hideNativeScrollers(_ v: NSView) {
        if let sv = v as? NSScrollView {
            sv.hasVerticalScroller = false
            sv.hasHorizontalScroller = false
            sv.verticalScrollElasticity = .none
            sv.horizontalScrollElasticity = .none
            sv.scrollerStyle = .overlay
            sv.autohidesScrollers = true
        }
        for sub in v.subviews { hideNativeScrollers(sub) }
    }
}
