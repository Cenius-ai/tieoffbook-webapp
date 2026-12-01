#!/usr/bin/env bash
# TieOffBook demo: the whole tool end to end, non-interactively, in a throwaway store.
# Your real ~/.tieoffbook/ is never touched.
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
DEMO_PASSPHRASE="tieoffbook-demo"
DEMO_HOME="$(mktemp -d "${TMPDIR:-/tmp}/tieoffbook-demo.XXXXXX")"
export TIEOFFBOOK_HOME="$DEMO_HOME"
trap 'rm -rf "$DEMO_HOME"' EXIT

heading() {
  printf '\n\033[1m== %s\033[0m\n' "$*"
}

# Echo the command about to run, quoting any argument that contains a space.
show() {
  local rendered="" arg
  for arg in "$@"; do
    case "$arg" in
      *" "*) rendered="${rendered}\"${arg}\" " ;;
      *) rendered="${rendered}${arg} " ;;
    esac
  done
  printf '\n$ tieoffbook.py %s\n' "${rendered% }"
}

run() {
  show "$@"
  set +e
  "$PY" tieoffbook.py "$@"
  local code=$?
  set -e
  printf '(exit %s)\n' "$code"
}

heading "TieOffBook demo — throwaway store at $TIEOFFBOOK_HOME"

run --version

heading "1. The passphrase gate"

printf '\n$ printf "<passphrase>\\n<passphrase>\\n" | tieoffbook.py auth init\n'
printf '%s\n%s\n' "$DEMO_PASSPHRASE" "$DEMO_PASSPHRASE" | "$PY" tieoffbook.py auth init

run knots list
printf '(the line above is the gate: no session, no data)\n'

printf '\n$ printf "<passphrase>\\n" | tieoffbook.py auth login\n'
printf '%s\n' "$DEMO_PASSPHRASE" | "$PY" tieoffbook.py auth login

run auth status

heading "2. Knot log with tie-in check"

run knots add --route "Sunset Arete" --grade 5.9 --knot clove-hitch
run knots add --route "Morning Glory" --grade 5.10a --knot figure-eight-follow-through --checked
run knots add --route "Arête du Soleil" --grade V4 --knot water-knot
run knots add --route "Bad Idea" --grade 5.9 --knot harpoon-hitch
run knots list
run knots check 1
run knots check 3
run knots list

heading "3. Anchor setup checklist"

run anchors start --route "North Ridge"
run anchors tick harness-double-back
run anchors tick rope-through-belay-device
run anchors tick rope-through-belay-device-2
run anchors tick knot-tied-and-dressed
run anchors show
run anchors complete
run anchors show

heading "4. Partner ascent history"

run partners add --partner Ana --route "Sunset Arete" --date 2024-06-01 --style lead
run partners add --partner Ben --route "East Slab" --date 2024-05-01 --style top-rope
run partners add --partner ben --route "North Ridge" --date 2024-07-01 --style follow
run partners add --partner Ana --route "Morning Glory" --style top-rope
run partners add --partner Ana --route "Nowhere" --date 2024-13-40 --style lead
run partners list
run partners list --partner ana
run partners list --partner Zed

heading "5. Machine-readable output and locking up"

run knots list --json
run partners list --partner ben --json
run auth logout
run knots list

heading "Demo complete — the throwaway store was deleted"
