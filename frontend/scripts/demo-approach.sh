#!/usr/bin/env bash
# Live demo: SafeStep warns before a reported area, not after.
#
# Moves the iOS Simulator's location towards the "Fort, Colombo" demo area
# (centre 6.9355, 79.85, radius 600 m) in steps, pausing so the presenter can
# point at what the app shows. Mock data mode, time filter on "Any time".
#
# Usage:
#   frontend/scripts/demo-approach.sh [journey|watch|away|reset] [--auto]
#
#   journey  planned journey: warning ahead, then "in a reported area" (default)
#   watch    "Watch around me" with no plan: warning by direction of travel
#   away     walking away from an area: no warning
#   reset    clear the simulated location
#   --auto   pause a few seconds at each step instead of waiting for Enter
#
# Environment: SIM_DEVICE (default: booted), SPEED in m/s (default 7, about 5x
# walking pace; 1.4 is real walking), PAUSE seconds for --auto (default 5).
set -euo pipefail

DEVICE="${SIM_DEVICE:-booted}"
SPEED="${SPEED:-7}"
PAUSE="${PAUSE:-5}"
MODE="journey"
AUTO=0

usage() { sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; }

for arg in "$@"; do
  case "$arg" in
    journey|watch|away|reset) MODE="$arg" ;;
    --auto) AUTO=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; usage >&2; exit 1 ;;
  esac
done

if ! xcrun simctl list devices booted 2>/dev/null | grep -q Booted; then
  echo "No iOS Simulator is running. Start the app first: cd frontend && npm start, then press i." >&2
  exit 1
fi

bold=$'\033[1m'; dim=$'\033[2m'; coral=$'\033[38;5;209m'; reset=$'\033[0m'
step=0
say() { step=$((step + 1)); printf '\n%s%d. %s%s\n' "$bold" "$step" "$1" "$reset"; }
note() { printf '   %s\n' "$1"; }
expect() { printf '   %s→ On screen: %s%s\n' "$coral" "$1" "$reset"; }

pause() {
  if [ "$AUTO" -eq 1 ]; then sleep "$PAUSE"
  else read -r -p "   ${dim}Press Enter to continue…${reset}" _; fi
}

# Straight-line metres between two "lat,lon" points.
metres() {
  awk -v a="$1" -v b="$2" 'BEGIN {
    split(a, p, ","); split(b, q, ",");
    r = 3.14159265358979 / 180;
    dlat = (q[1] - p[1]) * r; dlon = (q[2] - p[2]) * r;
    h = sin(dlat / 2) ^ 2 + cos(p[1] * r) * cos(q[1] * r) * sin(dlon / 2) ^ 2;
    printf "%d", 2 * 6371000 * atan2(sqrt(h), sqrt(1 - h));
  }'
}

place() { xcrun simctl location "$DEVICE" set "$1"; }

# Walks from one point to the next and waits until the walk is over.
walk() {
  local total=0 previous="" point
  for point in "$@"; do
    if [ -n "$previous" ]; then total=$((total + $(metres "$previous" "$point"))); fi
    previous="$point"
  done
  xcrun simctl location "$DEVICE" start --speed="$SPEED" --interval=1 "$@" >/dev/null
  note "${dim}walking ${total} m…${reset}"
  local whole=${SPEED%.*}; [ "${whole:-0}" -ge 1 ] || whole=1
  sleep $(( total / whole + 2 ))
}

START="6.920,79.8495"   # Kollupitiya side, about 1.1 km south of the area's edge
FAR="6.925,79.85"       # about 570 m from the edge: nothing yet
NEAR="6.928,79.85"      # about 230 m from the edge: within the 300 m look-ahead
INSIDE="6.9355,79.85"   # the centre of the Fort demo area

case "$MODE" in
  reset)
    xcrun simctl location "$DEVICE" clear
    echo "Simulated location cleared."
    ;;

  journey)
    say "Start on the Kollupitiya side, south of Colombo Fort."
    place "$START"
    note "In the app: time filter on ${bold}Any time${reset} (Fort is an afternoon area: on any other"
    note "time of day it is hidden, and nothing will be said). Check the Fort circle is on the map."
    note "Then plan Kollupitiya Railway Station to Colombo Fort Railway Station,"
    note "Compare routes, then Start journey."
    pause

    say "Walking north along the route. The Fort area is still more than 300 m away."
    walk "$START" "$FAR"
    expect "the live journey card only. No warning yet."
    pause

    say "Getting close: about 230 m before the edge of the reported area."
    walk "$FAR" "$NEAR"
    expect "\"Reported area ahead · about 250 m\", naming Fort, Colombo."
    note "She is told before she is in it, with a buzz on a real phone, and can:"
    note "  Find another way (plans again from here), Share my trip, or OK."
    note "(Tapping Find another way ends this journey: run the script again to repeat.)"
    pause

    say "Carrying on into the area anyway."
    walk "$NEAR" "$INSIDE"
    expect "\"You are in a reported area\" (and a longer buzz on a real phone)."
    note "Each area is announced once on the way in and once on entering, not on every step."
    pause
    echo
    echo "Done. Run '$0 reset' to clear the simulated location."
    ;;

  watch)
    say "Already out and about, with no route planned."
    place "$START"
    note "In the app: time filter on ${bold}Any time${reset}, check the Fort circle is on the map,"
    note "then tap Watch around me."
    pause

    say "Walking north. With no route, \"ahead\" is the direction she is moving."
    walk "$START" "$FAR"
    expect "\"Watching around you\". No warning yet."
    pause

    say "About 230 m from the Fort area, heading straight for it."
    walk "$FAR" "$NEAR"
    expect "\"Reported area ahead · about 230 m\", with OK (no route to change, nothing to share)."
    pause

    say "Into the area."
    walk "$NEAR" "$INSIDE"
    expect "\"You are in a reported area\"."
    pause
    echo
    echo "Done. Run '$0 reset' to clear the simulated location."
    ;;

  away)
    say "Just outside the Fort area, about 120 m from its edge."
    place "6.929,79.85"
    note "In the app: time filter on ${bold}Any time${reset}, check the Fort circle is on the map,"
    note "then tap Watch around me."
    pause

    say "Walking south, away from the area."
    walk "6.929,79.85" "6.921,79.85"
    expect "no warning: the area is behind her, and she is moving away."
    note "Only an area she is heading for, or one within about 100 m, is mentioned."
    pause
    echo
    echo "Done. Run '$0 reset' to clear the simulated location."
    ;;
esac
