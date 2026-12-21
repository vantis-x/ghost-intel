#!/bin/bash
# Render-level check for the None button: needs ./build.sh first. Offscreen, no window.
# A mouse far from everything must draw the SAME picture as no mouse at all (None dark); a mouse on None must differ.
set -uo pipefail
cd "$(dirname "$0")"
T="$(mktemp -d "${TMPDIR:-/tmp}/ghost-window-render-XXXX")"
M=shots/ghost-4.moment.json
./ghost render --moment $M --out "$T/plain.png" >/dev/null
./ghost render --moment $M --out "$T/far.png" --mouse 5,5 >/dev/null
./ghost render --moment $M --out "$T/gap.png" --mouse 1720,700 >/dev/null    # between the cards, off every card
./ghost render --moment $M --out "$T/none.png" --mouse 1720,1360 >/dev/null  # on the None button
fail=0
cmp -s "$T/plain.png" "$T/far.png" && echo "PASS  mouse far away: None drawn dark, same as no mouse" || { echo "FAIL  None drawn hot with the mouse far away"; fail=1; }
cmp -s "$T/plain.png" "$T/gap.png" && echo "PASS  mouse between cards: None drawn dark" || { echo "FAIL  None hot in the gap"; fail=1; }
cmp -s "$T/plain.png" "$T/none.png" && { echo "FAIL  mouse on None changed nothing"; fail=1; } || echo "PASS  mouse on None: drawn inverted (differs)"
# ---- the note (--note) ----
same()  { cmp -s "$1" "$2" && echo "PASS  $3" || { echo "FAIL  $3"; fail=1; }; }
differ() { [ -s "$1" ] && [ -s "$2" ] && ! cmp -s "$1" "$2" && echo "PASS  $3" || { echo "FAIL  $3"; fail=1; }; }
./ghost render --moment $M --out "$T/note-rest.png" --note >/dev/null
differ "$T/plain.png" "$T/note-rest.png" "--note with nothing hovered: the always-on hint is drawn"
./ghost render --moment $M --out "$T/add.png" --note --hover 1 >/dev/null
differ "$T/note-rest.png" "$T/add.png" "--note with a hovered card: the card changes"
# the pill: one card hovered, once beside the pill and once on it. Only the pill can make these two differ.
read -r CX CY PX PY < <(./ghost render --moment $M --out "$T/g.png" --note --check-note 2>&1 >/dev/null | awk '/^probe /{print $2, $3, $4, $5}')
./ghost render --moment $M --out "$T/beside.png" --note --mouse "$CX,$CY" >/dev/null
./ghost render --moment $M --out "$T/onpill.png" --note --mouse "$PX,$PY" >/dev/null
differ "$T/beside.png" "$T/onpill.png" "mouse on the Add a note pill: it brightens"
./ghost render --moment $M --out "$T/open.png" --note --note-open 1 >/dev/null
./ghost render --moment $M --out "$T/typed.png" --note --note-open 1 --note-text "tighter spacing" >/dev/null
differ "$T/add.png" "$T/open.png" "--note-open: the note state is drawn"
differ "$T/open.png" "$T/typed.png" "--note-text: the words are drawn"
# the field with 1, 2, 4 and 9 lines of text, wrapped by the real text system; and the real fonts fit their boxes
# $M has four options on a 3440x1440 screen: wide cards, so the field is one row
for pair in "1:48" "2:68" "4:108" "9:108"; do
  n=${pair%:*}; h=${pair#*:}
  words=$(python3 -I -c 'import sys; print("\n".join(["a line"] * int(sys.argv[1])), end="")' "$n")
  got=$(./ghost render --moment $M --out "$T/l.png" --note --note-open 1 --note-text "$words" --check-note 2>&1 >/dev/null | grep '^note ')
  case "$got" in "note lines=$n height=$h "*) echo "PASS  $n lines of text: field is $h pt";; *) echo "FAIL  $n lines: $got"; fail=1;; esac
done
long=$(python3 -I -c 'print("word " * 400, end="")')
got=$(./ghost render --moment $M --out "$T/long.png" --note --note-open 1 --note-text "$long" --check-note 2>&1 >/dev/null | grep '^note ')
echo "$got" | awk '{split($2,a,"="); split($3,b,"="); exit !(a[2] > 4 && b[2] == 108)}' && echo "PASS  2,000 characters wrap and the field stays at 4 lines" || { echo "FAIL  long note: $got"; fail=1; }
for size in 3440x1440 1512x982; do
  ./ghost render --moment $M --size $size --out "$T/f.png" --note --check-note 2>&1 >/dev/null | awk '/^fits /{n++; if ($3+0 > $5+0) bad=1} END{exit !(n==4 && !bad)}' \
    && echo "PASS  $size: hint, pill, label and key text fit their boxes" || { echo "FAIL  $size: text does not fit its box"; fail=1; }
done
# the hint's words: 16 pt tall before this size change (13 pt mono), now at least 1.4 times that
for size in 3440x1440 1512x982; do
  ./ghost render --moment $M --size $size --out "$T/f.png" --note --check-note 2>&1 >/dev/null | awk '/^hinttext /{split($2,a,"="); split($3,k,"="); ok = (a[2] >= 1.4 * 16 && k[2]+0 <= $5+0)} END{exit !ok}' \
    && echo "PASS  $size: the hint's words are at least 1.4 times the old height" || { echo "FAIL  $size: hint words too small"; fail=1; }
done
# narrow cards (laptop size): the field has a row for the label and keys above the words
got=$(./ghost render --moment $M --size 1512x982 --out "$T/n.png" --note --note-open 1 --note-text "tighter spacing" --check-note 2>&1 >/dev/null | grep '^note ')
case "$got" in "note lines=1 height=74 "*) echo "PASS  1512x982: narrow card, field is 74 pt";; *) echo "FAIL  narrow card: $got"; fail=1;; esac
./ghost note-selfcheck || fail=1
for bad in "--note-open 1" "--note --note-open 4" "--note --note-text hi"; do
  ./ghost render --moment $M --out "$T/bad.png" $bad >/dev/null 2>&1 && { echo "FAIL  accepted: $bad"; fail=1; } || echo "PASS  refused: $bad"
done
# --note off must draw byte for byte what the window drew BEFORE the note line existed: build that version from git and
# compare. (If the plain look is changed on purpose, move BEFORE to the commit that changed it.)
BEFORE="${GHOST_BEFORE:-72fa9dd}"
if git cat-file -e "$BEFORE^{commit}" 2>/dev/null; then
  mkdir "$T/before"
  git -C .. archive "$BEFORE" ghostwin/Sources ghostwin/build.sh | tar -x -C "$T/before"
  if nice -n 19 bash "$T/before/ghostwin/build.sh" >/dev/null; then
    n=0
    for args in "" "--hover 1" "--hover none" "--size 1440x900" "--size 1440x900 --hover 0"; do
      for m in shots/ghost-2.moment.json shots/ghost-3.moment.json $M; do
        n=$((n+1))
        "$T/before/ghostwin/ghost" render --moment $m --out "$T/old-$n.png" $args >/dev/null
        ./ghost render --moment $m --out "$T/new-$n.png" $args >/dev/null
        cmp -s "$T/old-$n.png" "$T/new-$n.png" || { echo "FAIL  --note off differs from $BEFORE: $m $args"; fail=1; n=-100; }
      done
    done
    [ "$n" -gt 0 ] && echo "PASS  --note off: $n renders byte-identical to $BEFORE"
  else
    echo "FAIL  could not build the $BEFORE version to compare with"; fail=1
  fi
else
  echo "SKIP  byte comparison: commit $BEFORE is not in this clone"
fi
exit $fail
