#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# arcclk_session.sh -- the first hardware session of arcclk (ERISC_NOTES
# 9.23), start to finish, one log file to send back.
#
#   cd srcs/host/tools/probes
#   ./arcclk_session.sh                # steps 0-6, then release all cards
#   ./arcclk_session.sh --leave 1000   # same, but leave every card at
#                                      # 1000 for a run (--no-chip-reset)
#   ./arcclk_session.sh --busy         # firmware 18.8: GO_BUSY instead
#                                      # of --at 1000 (no cap there)
#   ./arcclk_session.sh --busy --leave # same, leave every card busy
#   ./arcclk_session.sh --mock         # dry run: arcclk --mock, no tt-smi
#                                      # (--mock-fw 18: fake 18.8 cards)
#   --soak S (default 60), --outdir DIR (default: here) work with any of
#   these; the env vars MOCK, MOCK_FW, SOAK_S, OUTDIR, STOP_C, TT_SMI
#   still set the defaults.
#
# Steps (each logged; any failure stops the session, then step 9 runs):
#   0  refuse if mfmxctl or tt-smi is running; build arcclk; list cards
#   1  read every card (expect 800 MHz, mode 3)
#   2  card 0: --at 1000 (--busy: GO_BUSY), read back
#   3  tt-smi -r, then read card 0: did the reset clear it (back to
#      800)?  (if not, --release card 0 so the next step starts clean)
#   4  every card: --at 1000 (--busy: GO_BUSY), read back
#   5  soak 60 s: read every card every 10 s (clock, VCORE, power,
#      temp); any card at STOP_C (70) C or more ends it (step 9)
#   6  every card: --release (skipped with --leave: --leave MHZ steps
#      every card up to MHZ in +200 MHz steps and stays there; --busy
#      --leave leaves every card busy)
#   9  on any failure: --release every card touched, report, exit 1
# Firmware 18.8 (the QB, 2026-12-06) has no host fmax: --at fails at
# step 2, so use --busy there (ERISC_NOTES 9.23).
# NEVER sends FORCE_AICLK (arcclk cannot).  Never kill it with -9: Ctrl-C
# is caught and still releases the cards.
#
# The log is arcclk-session-<date>-<time>.log next to this script.

set -u
HERE=$(cd "$(dirname "$0")" && pwd)
OUTDIR=${OUTDIR:-$HERE}         # where the log and the arcclk binary go
TT_SMI=${TT_SMI:-/opt/tenstorrent/pipx/bin/tt-smi}
MOCK=${MOCK:-0}
SOAK_S=${SOAK_S:-60}
STOP_C=${STOP_C:-70}
LEAVE=0                         # --leave MHZ, or 1 with --busy
WANT_LEAVE=0
LEAVE_MHZ=""
BUSY=0
TOUCHED=""
USAGE="usage: $0 [--busy] [--leave [MHZ]] [--mock] [--mock-fw N]
       [--soak S] [--outdir DIR]
  --leave MHZ without --busy (1000..1350); --leave alone with --busy"

num() {                         # $1 = option, $2 = value: digits only
  case "$2" in
    ''|*[!0-9]*) echo "$1 needs a number"; echo "$USAGE"; exit 2 ;;
  esac
}

while [ $# -gt 0 ]; do
  case "$1" in
    --busy) BUSY=1 ;;
    --leave)
      WANT_LEAVE=1
      case "${2:-}" in
        [0-9]*) LEAVE_MHZ=$2; shift ;;
      esac ;;
    --mock) MOCK=1 ;;
    --mock-fw) num "$1" "${2:-}"; export MOCK_FW=$2; shift ;;
    --soak) num "$1" "${2:-}"; SOAK_S=$2; shift ;;
    --outdir) [ -n "${2:-}" ] || { echo "$USAGE"; exit 2; }
              OUTDIR=$2; shift ;;
    *) echo "$USAGE"; exit 2 ;;
  esac
  shift
done
if [ "$WANT_LEAVE" = 1 ]; then
  if [ "$BUSY" = 1 ]; then
    [ -z "$LEAVE_MHZ" ] || { echo "--busy --leave takes no MHZ"; exit 2; }
    LEAVE=1
  else
    num --leave "$LEAVE_MHZ"
    LEAVE=$LEAVE_MHZ
    if [ "$LEAVE" -lt 1000 ] || [ "$LEAVE" -gt 1350 ]; then
      echo "--leave MHZ must be 1000..1350"
      exit 2
    fi
  fi
fi
STAMP=$(date +%Y%m%d-%H%M%S)
LOG="$OUTDIR/arcclk-session-$STAMP.log"
BIN="$OUTDIR/arcclk"

UP=(--at 1000)
UPNAME="1000"
if [ "$BUSY" = 1 ]; then
  UP=(--busy)
  UPNAME="busy (firmware fmax)"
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

log "arcclk session $STAMP  (MOCK=$MOCK, busy=$BUSY, leave=$LEAVE)"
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
log "== step 2: card 0 to $UPNAME"
TOUCHED="0"
clk 0 "${UP[@]}" || bail "card 0 ${UP[*]}"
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
if echo "$OUT" | grep -q "AICLK 800 MHz"; then
  log "RESULT step 3: the reset cleared it (back to 800)"
else
  log "RESULT step 3: the reset did NOT clear it (not 800); releasing"
  clk 0 --release || bail "release of card 0"
fi

# ---- step 4
log ""
log "== step 4: every card to $UPNAME"
for d in $CARDS; do
  case " $TOUCHED " in *" $d "*) ;; *) TOUCHED="$TOUCHED $d" ;; esac
  OUT=$(clk "$d" "${UP[@]}") || bail "card $d ${UP[*]}"
  echo "$OUT"
  echo "$OUT" | grep -q "  OK: " ||
    log "NOTE card $d: did not get there (see above)"
done

# ---- step 5
log ""
log "== step 5: soak ${SOAK_S} s at $UPNAME, reading every 10 s" \
    "(stop at ${STOP_C} C)"
t=0
while [ "$t" -lt "$SOAK_S" ]; do
  sleep 10
  t=$((t + 10))
  log "-- t=${t}s"
  for d in $CARDS; do
    OUT=$(clk "$d") || bail "read of card $d during the soak"
    echo "$OUT"
    c=$(echo "$OUT" | sed -n 's/.*TEMP \([0-9]*\)\.[0-9]* C.*/\1/p')
    if [ -n "$c" ] && [ "$c" -ge "$STOP_C" ]; then
      bail "card $d at ${c} C (stop at ${STOP_C} C)"
    fi
  done
done

# ---- step 6
log ""
if [ "$BUSY" = 1 ] && [ "$LEAVE" = 1 ]; then
  log "== step 6: leaving every card busy.  Next: mfmxctl with"
  log "   --no-chip-reset (a chip reset may undo it: see step 3);"
  log "   afterwards ./arcclk --dev N --release on each card (or"
  log "   tt-smi -r)."
elif [ "$BUSY" = 0 ] && [ "$LEAVE" -gt 0 ]; then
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
