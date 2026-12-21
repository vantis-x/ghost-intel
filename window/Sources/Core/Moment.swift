import Foundation

struct Moment {
    var pickId: String
    var project: String
    var question: String      // required: what is being decided, e.g. "what the empty list looks like in your app"
    var options: [String]
    var doneLabel: String? = nil      // a refine round: "This is it" (or after a build: "Yes, I'm done"); nil = no such button
    var noneLabel: String? = nil      // replaces "None of these" (after a build: "Keep refining")
    var history: [String] = []        // a refine round: earlier rounds' picks, oldest first, shown in a small strip
    var waiting: Int = 0              // the one queue: how many more asks wait behind this picker (any terminal, any project)
    var nextProjects: [String] = []   // their projects, each once, in the order they will be shown
    var canLater: Bool = false        // the "Decide later" button: the agent goes on with its guess, this ask comes back later
}

struct MomentError: Error, CustomStringConvertible {
    let description: String
}

extension Moment {
    /// The strip's small label: DECIDING, and the project this picker is for when there is one ("DECIDING · SHOP").
    var decidingLabel: String {
        let p = project.trimmingCharacters(in: .whitespacesAndNewlines)
        return p.isEmpty ? "DECIDING" : "DECIDING \u{00B7} " + String(p.prefix(40)).uppercased()
    }
    /// The queue line at the right end of the strip: nil when nothing waits. ("2 MORE WAITING", "Next: blog, docs")
    var waitingText: (count: String, next: String)? {
        guard waiting > 0 else { return nil }
        let names = nextProjects.map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
        return ("\(waiting) MORE WAITING", names.isEmpty ? "" : "Next: " + names.joined(separator: ", "))
    }
    /// The question as shown after the DECIDING label (a leading "Deciding:" is dropped, so it is never said twice).
    var questionText: String {
        guard question.lowercased().hasPrefix("deciding:") else { return question }
        return String(question.dropFirst("deciding:".count)).trimmingCharacters(in: .whitespaces)
    }
    /// moment.json: { pick_id, project, question?, options: [ {html} ... 1 to 4 ] }
    /// An option may also be a bare HTML string (that is how data/picks.jsonl stores them).
    static func parse(_ data: Data) throws -> Moment {
        guard let obj = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
            throw MomentError(description: "moment is not a JSON object")
        }
        guard let q = (obj["question"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !q.isEmpty else {
            throw MomentError(description: "question is required (what is being decided)")
        }
        // lane 19p: a show card (the person asked to see options) holds up to 12; the plain picker stays at 4
        let most = obj["card"] is [String: Any] ? Card.maxChoices : 4
        guard let raw = obj["options"] as? [Any], (1...most).contains(raw.count) else {
            throw MomentError(description: "options must be a list of 1 to \(most)")
        }
        var html: [String] = []
        for (i, o) in raw.enumerated() {
            if let s = o as? String, !s.isEmpty { html.append(s) }
            else if let d = o as? [String: Any], let s = d["html"] as? String, !s.isEmpty { html.append(s) }
            else { throw MomentError(description: "option \(i) has no html") }
        }
        func label(_ k: String) -> String? {
            guard let s = (obj[k] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !s.isEmpty else { return nil }
            return String(s.prefix(40))
        }
        let hist = ((obj["history"] as? [Any]) ?? []).compactMap { ($0 as? String).map { String($0.prefix(80)) } }
        let queue = obj["queue"] as? [String: Any] ?? [:]
        let waiting = max(0, (queue["waiting"] as? Int) ?? 0)
        let next = ((queue["next"] as? [Any]) ?? []).compactMap { ($0 as? String).map { String($0.prefix(40)) } }
        return Moment(pickId: (obj["pick_id"] as? String) ?? "", project: (obj["project"] as? String) ?? "",
                      question: q, options: html, doneLabel: label("done_label"), noneLabel: label("none_label"),
                      history: Array(hist.suffix(12)), waiting: waiting, nextProjects: Array(next.prefix(12)),
                      canLater: (obj["later"] as? Bool) ?? false)
    }
}
