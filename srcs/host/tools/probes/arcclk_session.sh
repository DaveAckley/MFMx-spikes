#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# arcclk_session.sh -- the first hardware session of arcclk (ERISC_NOTES
# 9.23), start to finish, one log file to send back.
#
#   cd srcs/host/tools/probes
#   ./arcclk_session.sh                # steps 0-6, then release all cards
#   ./arcclk_session.sh --leave 1000   # same, but leave every card at
#                                      # 1000 for a run (--no-chip-reset)
#   MOCK=1 ./arcclk_session.sh         # dry run: arcclk --mock, no tt-smi
#
# Steps (each logged; any failure stops the session, then step 9 runs):
#   0  refuse if mfmxctl or tt-smi is running; build arcclk; list cards
#   1  read every card (expect 800 MHz, mode 3)
#   2  card 0: --at 1000, read back
#   3  tt-smi -r, then read card 0: did the reset clear the cap+busy?
#      (if not, --release card 0 so the next step starts clean)
#   4  every card: --at 1000, read back; all must reach 1000 or say why
#   5  soak 60 s: read every card every 10 s (clock, VCORE, power, temp)
#   6  every card: --release (skipped with --leave MHZ, which instead
#      steps every card up to MHZ in +200 MHz steps and stays there)
#   9  on any failure: --release every card touched, report, exit 1
# NEVER sends FORCE_AICLK (arcclk cannot).  Never kill it with -9: Ctrl-C
# is caught and still releases the cards.
#
# The log is arcclk-session-<date>-<time>.log next to this script.

set -u
HERE=$(cd "$(dirname "$0")" && pwd)
OUTDIR=${OUTDIR:-$HERE}         # where the log and the arcclk binary go
STAMP=$(date +%Y%m%d-%H%M%S)
LOG="$OUTDIR/arcclk-session-$STAMP.log"
BIN="$OUTDIR/arcclk"
TT_SMI=${TT_SMI:-/opt/tenstorrent/pipx/bin/tt-smi}
MOCK=${MOCK:-0}
SOAK_S=${SOAK_S:-60}
LEAVE=0
TOUCHED=""

if [ "${1:-}" = "--leave" ]; then
  LEAVE=${2:-0}
  case "$LEAVE" in
    ''|*[!0-9]*) echo "usage: $0 [--leave MHZ]"; exit 2 ;;
  esac
  if [ "$LEAVE" -lt 1000 ] || [ "$LEAVE" -gt 1350 ]; then
    echo "--leave MHZ must be 1000..1350"
    exit 2
  fi
elif [ $# -gt 0 ]; then
  echo "usage: $0 [--leave MHZ]"
  exit 2
fi

log() { echo "$*" | tee -a "$LOG"; }

# arcclk on card $1 with the rest of the arguments; output to the log.
clk() {
  local dev=$1
  shift
  local how=(--dev "$dev")
  [ "$MOCK" = 1 ] && how=(--mock)
  log "\$ arcclk ${how[*]} $*"
  MOCK_STATE="$OUTDIR/mock-card$dev.state" "$BIN" "${how[@]}" "$@" 2>&1 |
    tee -a "$LOG"
  return "${PIPESTATUS[0]}"
}

release_all() {
  local d
  for d in $TOUCHED; do
    clk "$d" --release || log "!! release of card $d FAILED: check it"
  done
}

bail() {
  log ""
  log "== FAILED: $*"
  log "== step 9: releasing every card touched: ${TOUCHED:-none}"
  release_all
  log "== session ended in FAILURE; send back $LOG"
  exit 1
}

trap 'bail "interrupted"' INT TERM

log "arcclk session $STAMP  (MOCK=$MOCK, leave=$LEAVE)"
log "host $(hostname)  git $(git -C "$HERE" rev-parse --short HEAD 2>/dev/null)"

# ---- step 0
log ""
log "== step 0: idle check, build, cards"
if [ "$MOCK" != 1 ]; then
  if pgrep -f mfmxctl.py >/dev/null; then bail "mfmxctl is running"; fi
  if pgrep -f tt-smi >/dev/null; then bail "tt-smi is running"; fi
fi
g++ -std=c++17 -O2 -Wall -Wextra -Werror "$HERE/arcclk.cpp" -o "$BIN" \
  2>&1 | tee -a "$LOG"
[ "${PIPESTATUS[0]}" = 0 ] || bail "arcclk did not build"
CARDS=""
if [ "$MOCK" = 1 ]; then
  CARDS="0 1 2 3"
  rm -f "$OUTDIR"/mock-card?.state   # fake cards start at boot state
else
  for f in /dev/tenstorrent/*; do
    n=$(basename "$f")
    case "$n" in *[!0-9]*) continue ;; esac
    CARDS="$CARDS $n"
  done
fi
CARDS=$(echo $CARDS)
[ -n "$CARDS" ] || bail "no cards in /dev/tenstorrent"
log "cards: $CARDS"
for d in $CARDS; do
  [ -r "/sys/class/tenstorrent/tenstorrent!$d/tt_aiclk" ] &&
    log "sysfs tt_aiclk card $d: $(cat "/sys/class/tenstorrent/tenstorrent!$d/tt_aiclk")"
done

# ---- step 1
log ""
log "== step 1: read every card"
for d in $CARDS; do
  clk "$d" || bail "read of card $d"
done

# ---- step 2
log ""
log "== step 2: card 0 to 1000"
TOUCHED="0"
clk 0 --at 1000 || bail "card 0 --at 1000"
clk 0 || bail "read of card 0"

# ---- step 3
log ""
log "== step 3: does tt-smi -r clear it?"
if [ "$MOCK" = 1 ]; then
  log "(mock: no tt-smi -r; the fake card keeps its state)"
else
  log "\$ $TT_SMI -r"
  "$TT_SMI" -r 2>&1 | tee -a "$LOG"
  [ "${PIPESTATUS[0]}" = 0 ] || bail "tt-smi -r failed"
fi
OUT=$(clk 0) || bail "read of card 0 after the reset"
echo "$OUT"
if echo "$OUT" | grep -q "AICLK 1000 MHz"; then
  log "RESULT step 3: the reset did NOT clear it (still 1000); releasing"
  clk 0 --release || bail "release of card 0"
else
  log "RESULT step 3: the reset cleared it (no longer 1000)"
fi

# ---- step 4
log ""
log "== step 4: every card to 1000"
for d in $CARDS; do
  case " $TOUCHED " in *" $d "*) ;; *) TOUCHED="$TOUCHED $d" ;; esac
  OUT=$(clk "$d" --at 1000) || bail "card $d --at 1000"
  echo "$OUT"
  echo "$OUT" | grep -q "OK: capped" ||
    log "NOTE card $d: did not reach 1000 (see BELOW CAP above)"
done

# ---- step 5
log ""
log "== step 5: soak ${SOAK_S} s at 1000, reading every 10 s"
t=0
while [ "$t" -lt "$SOAK_S" ]; do
  sleep 10
  t=$((t + 10))
  log "-- t=${t}s"
  for d in $CARDS; do
    clk "$d" || bail "read of card $d during the soak"
  done
done

# ---- step 6
log ""
if [ "$LEAVE" -gt 0 ]; then
  log "== step 6: leaving every card at $LEAVE (steps of +200)"
  for d in $CARDS; do
    m=1000
    while [ "$m" -lt "$LEAVE" ]; do
      m=$((m + 200))
      [ "$m" -gt "$LEAVE" ] && m=$LEAVE
      clk "$d" --at "$m" || bail "card $d --at $m"
    done
  done
  log "== cards left at up to $LEAVE MHz.  Next: mfmxctl with"
  log "   --no-chip-reset (a chip reset would undo it); afterwards"
  log "   ./arcclk --dev N --release on each card (or tt-smi -r)."
else
  log "== step 6: release every card"
  for d in $CARDS; do
    clk "$d" --release || bail "release of card $d"
  done
  for d in $CARDS; do
    clk "$d" || bail "final read of card $d"
  done
fi
trap - INT TERM
log ""
log "== session OK; send back $LOG"
