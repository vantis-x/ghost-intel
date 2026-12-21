#!/bin/bash
# Logic tests: layout, signal math, JSON shape. No window, no WebKit.
#   ./test.sh              run the tests
#   ./test.sh --prove-red  break the layout rules on a temp copy and check the tests go RED (they must)
set -euo pipefail
cd "$(dirname "$0")"
T="$(mktemp -d "${TMPDIR:-/tmp}/ghost-window-XXXX")"
if [ "${1:-}" = "--prove-red" ]; then
  fail=0
  mutate() {  # name, file, sed expression
    cp Sources/Core/*.swift "$T/"
    sed -i '' "$3" "$T/$2"
    if cmp -s "Sources/Core/$2" "$T/$2"; then echo "MUTATION NOT APPLIED: $1"; fail=1; return; fi
    swiftc -swift-version 5 -O "$T"/*.swift Tests/main.swift -o "$T/t" 2>/dev/null
    if "$T/t" >"$T/out" 2>&1; then echo "STILL GREEN (bad): $1"; fail=1; else echo "red as expected: $1 -> $(tail -1 "$T/out")"; fi
    rm -f "$T"/*.swift "$T"/t
  }
  mutate "4 options in one row, not 2x2" Layout.swift 's/n == 4 ? 2 : n/n/'
  mutate "cards run past the screen margin" Layout.swift 's/display.width - 2 \* margin/display.width/'
  mutate "tab drawn over the card" Layout.swift 's/y: card.minY - tabSize.height/y: card.minY/'
  mutate "None hot whenever the mouse is off the cards (the live bug)" Hover.swift 's/return State(card: Layout.cardIndex(at: p, cards: cards), none: false)/let c = Layout.cardIndex(at: p, cards: cards); return State(card: c, none: c == -1)/'
  mutate "note not trimmed" Note.swift 's/}).trimmingCharacters(in: .whitespacesAndNewlines)$/})/;s/out = out.trimmingCharacters(in: .whitespacesAndNewlines)/out = String(out)/'
  mutate "note not cut at 2000" Note.swift 's/maxLength = 2000/maxLength = 20000/'
  mutate "note still cut at 200" Note.swift 's/maxLength = 2000/maxLength = 200/'
  mutate "the field never stops growing" Layout.swift 's/min(max(lines, 1), Note.maxLines)/max(lines, 1)/'
  mutate "Shift+Return sends" Note.swift 's/return shift ? .lineBreak : .send/return .send/'
  mutate "the hint sits on the None button" Layout.swift 's/x: max(min(none.maxX + alwaysHintGap, right - alwaysHintSize.width), none.maxX + alwaysHintMinGap)/x: none.midX/'
  mutate "the field back under its card" Layout.swift 's/y: card.maxY - noteInset - h/y: card.maxY + 8/'
  mutate "hot keys held while the note line is open" Note.swift 's/if finished || noteOpen {/if finished {/'
  mutate "a click on the chosen card sends (double click on Add a note)" Note.swift 's/? .ignore : .pick/? .pick : .pick/'
  mutate "lost keyboard leaves the line open" Note.swift 's/if let c = card { drafts\[c\] = typed }/if let c = card { drafts[c] = typed; return }/'
  mutate "a timeout carries the unsent note" Output.swift 's/if !timedOut, chosen != nil,/if chosen != nil,/'
  mutate "This is it answered as None of these" Output.swift 's/o\["none"\] = false/o["none"] = true/'
  mutate "Decide later drawn over None" Layout.swift 's/x: anchor.minX - doneGap - noneSize.width/x: anchor.minX/'
  mutate "Decide later answered as None of these" Output.swift 's/o\["later"\] = true/o["none"] = true/'
  mutate "typing a note does not count as being there" Presence.swift 's/let here = moved || keyed || noteOpen/let here = moved/'
  mutate "EARLIER hidden when the button row is full" Layout.swift 's/return r.maxY <= display.height - margin \/ 2 \&\& r.width >= historyMinWidth ? r : .zero/return .zero/'
  mutate "This is it drawn over None" Layout.swift 's/x: none.minX - doneGap - noneSize.width/x: none.minX/'
  # lane 14: the card windows
  mutate "card docked top left" Card.swift 's/x: visible.maxX - edge - w/x: visible.minX + edge/'
  mutate "card wider than the screen" Card.swift 's/let w = min(width, max(200, visible.width - 2 \* edge))/let w = width/'
  mutate "a timeout carries the key" Card.swift 's/if !timedOut, let k = a\["key"\]/if let k = a["key"]/'
  mutate "a choice that was not shown is sent" Card.swift 's/if !timedOut, let c = a\["chosen"\] as? Int, (0..<count).contains(c)/if !timedOut, let c = a["chosen"] as? Int/'
  mutate "a script can move the card page" Card.swift 's/if loaded { return false }/if false { return false }/'
  mutate "Later answered as None" Card.swift 's/"none": chosen == nil \&\& !later/"none": chosen == nil/'
  mutate "the pinned notes are dropped from the answer" Card.swift 's/o\["notes"\] = list/_ = list/'
  # lane 19b: who has the keyboard
  mutate "the card keeps the keyboard after the mouse left" Card.swift 's/if !inside \&\& !noteOpen { holding = false; return .give }/if false { holding = false; return .give }/'
  mutate "a brush of the trackpad mid-word takes the keyboard" Card.swift 's/secondsSinceKey >= KeyFocus.quiet, now - at < secondsSinceKey/now - at < secondsSinceKey/'
  mutate "a mouse lying on the card takes the keyboard when typing stops" Card.swift 's/secondsSinceKey >= KeyFocus.quiet, now - at < secondsSinceKey/secondsSinceKey >= KeyFocus.quiet/'
  mutate "a card that appears under a resting mouse takes the keyboard" Card.swift 's/if !inside { movedOnCard = nil } else if moved { movedOnCard = now }/movedOnCard = inside ? now : nil/'
  mutate "a note line loses the keyboard when the mouse leaves" Card.swift 's/if !inside \&\& !noteOpen { holding = false; return .give }/if !inside { holding = false; return .give }/'
  mutate "a keyboard taken away is not noticed" Card.swift 's/if !isKey { holding = false; movedOnCard = nil; return .give }/if false { return .give }/'
  mutate "a keyboard taken away is taken straight back" Card.swift 's/if !isKey { holding = false; movedOnCard = nil; return .give }/if !isKey { holding = false; return .give }/'
  exit $fail
fi
swiftc -swift-version 5 -O Sources/Core/*.swift Tests/main.swift -o "$T/tests"
"$T/tests"
