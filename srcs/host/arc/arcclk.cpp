// SPDX-License-Identifier: GPL-3.0-or-later
// arcclk.cpp -- run the Blackhole AI clock (AICLK) faster WITHOUT forcing
// it: cap it with the host fmax limit, then tell the firmware we are busy.
// Every firmware limit (thermal, TDP, TDC, voltage, droop) stays in
// charge and can still pull the clock down.  arcpeek stays read-only and
// arcmsg stays TEST + GET_AICLK.  ERISC_NOTES 9.23.
//
// Built with the MFMx module (srcs/host/arc/CMakeLists.txt) and installed
// beside it, where mfmxctl's `clock` finds it.  By hand, in this folder:
//   g++ -std=c++17 -O2 -Wall -Wextra -Werror arcclk.cpp -o arcclk
//   ./arcclk --dev 0               read: clock, mode, VCORE, power, temp
//   ./arcclk --dev 0 --at 1000     host fmax 1000, then GO_BUSY; read back
//   ./arcclk --dev 0 --busy        GO_BUSY only (no cap); read back
//   ./arcclk --dev 0 --release     GO_LONG_IDLE, then host fmax off
//   ./arcclk --mock [ACTION]       fake ARC, no hardware (MOCK_FW=18:
//                                  a firmware without 0x23)
//
// FIRMWARE 18.8 (the QB, 2026-12-06): it has no SET_ASIC_HOST_FMAX and
// answers 0x23 with 0xff, its reply to any unknown message (ERISC_NOTES
// 9.23; the cap came in v19.8.0).  There --at cannot work, and --busy
// is the only unforced way up: the busy min arbiter takes the clock to
// the fwtable Fmax (telemetry AICLK_LIMIT_MAX), and every max arbiter
// (TDP, TDC, thermal, board power, voltage, GDDR thermal) still caps it.
// No MHz to choose and no step guard: Liv chose this (2026-12-06).
// --release treats a 0xff on its restore_default as "nothing to restore".
//
// FORCE_AICLK (0x33) is NOT in this tool and never sent: a forced clock
// overrides every limit in the firmware (Liv 2026-12-05: no forcing, not
// even once).  If a read shows mode 2 (PPM forced), someone else forced
// it: arcclk then refuses to act; `tt-smi -r` restarts the ARC.
//
// SAFETY.  One action per run, on ONE named card.  Nothing else may be
// sending ARC messages to that card meanwhile (tt-smi, another tool): the
// kernel and tt-smi use the same message queues and there is no locking;
// queue 3 by default, and a queue that is not empty is refused.  mfmxctl
// runs it only after boot, before 'start', and at shutdown (its own
// open of /dev/tenstorrent/N, beside mfmxctl's; fine on the QB).
// --at MHZ is refused unless MHZ is in [800, min(1350, telemetry
// AICLK_LIMIT_MAX)], at most 250 above the clock read just before (step
// 1000, 1200, 1300; down is always allowed) and, going up, ASIC_TEMP is
// under 60 C.  The cap is sent FIRST and GO_BUSY only if the cap was
// accepted, so the clock never passes the cap (busy alone means fmax).
// --at and --busy act only on firmware bundles whose source was read
// (fw_ok: busy 18.8 .. 19.x, host fmax 19.8 .. 19.x); --release always.
// A chip reset (tt-smi -r) restarts the ARC and so undoes both
// (ERISC_NOTES 9.24): check with a plain read afterwards.
//
// FIRMWARE (tt-zephyr-platforms main, read 2026-12-05: smc_msg.h,
// msgqueue.h, aiclk_ppm.c/.h; the dispatcher msgqueue.c not read):
//   target = highest enabled MIN arbiter (fmin; busy = fmax while busy),
//   capped by the lowest enabled MAX arbiter (fmax, TDP, fast TDC, TDC,
//   thermal, board power, voltage, GDDR thermal, droop slow/critical,
//   host fmax), then the host fmin floor.  The host fmax arbiter is OFF
//   at boot.
//   SET_ASIC_HOST_FMAX 0x23  word 1 = MHz (exit code 1 unless 800..1400),
//                            word 2 bit 0 = restore_default (arbiter off)
//   GET_AICLK          0x34  reply data[1] = MHz, data[2] = mode (1
//                            uncontrolled, 2 PPM forced, 3 PPM unforced)
//   AICLK_GO_BUSY      0x52, AICLK_GO_LONG_IDLE 0x54  word 0 only: set or
//                            clear the busy min arbiter
// Port, queues, telemetry: ArcHost.h (ERISC_NOTES 9.17, 9.18).
//
// RESULT LINE.  Every run that got past its arguments ends with one line
//   ARCCLK action=A result=R sent=S mhz=N fmax=N mode=N fw=0xHEX
// for programs (machine_clock.py); the lines above it are for people and
// may change.  A = read|at|busy|release.  R = read (a plain read), ok,
// below (under the cap or the fmax), notup, released, refused (nothing
// sent), rejected (the firmware said no), noanswer (sent, no clean
// answer), error (could not open or talk to the card).  S: did the
// action's state-changing message (GO_BUSY; GO_LONG_IDLE for release)
// take effect: yes, maybe (sent without a clean answer), none.  A value
// not read is '-'.
#include "ArcHost.h"

namespace {

using namespace arc;

// The whitelist.  Nothing else can be sent by this tool (no FORCE_AICLK).
constexpr uint32_t MSG_SET_ASIC_HOST_FMAX = 0x23;
constexpr uint32_t MSG_GET_AICLK = 0x34;
constexpr uint32_t MSG_GO_BUSY = 0x52;
constexpr uint32_t MSG_GO_LONG_IDLE = 0x54;

constexpr uint32_t MODE_FORCED = 2;   // GET_AICLK data[2]

// Our own limits (the firmware's host fmax range is 800..1400).
constexpr uint32_t OUR_MIN_MHZ = 800;
constexpr uint32_t OUR_MAX_MHZ = 1350;
constexpr uint32_t MAX_STEP_UP_MHZ = 250;
constexpr double MAX_TEMP_UP_C = 60.0;

enum class Action { READ, AT, BUSY, RELEASE };

// The RESULT LINE's fields, filled in as the run goes.
struct Result {
  const char* action = "read";
  const char* result = "error";
  const char* sent = "none";
  long mhz = -1, fmax = -1, mode = -1;
  long long fw = -1;
  void print() const {
    printf("ARCCLK action=%s result=%s sent=%s", action, result, sent);
    const char* names[] = {"mhz", "fmax", "mode"};
    const long vals[] = {mhz, fmax, mode};
    for (unsigned i = 0; i < 3; ++i) {
      if (vals[i] < 0) printf(" %s=-", names[i]);
      else printf(" %s=%ld", names[i], vals[i]);
    }
    if (fw < 0) printf(" fw=-\n");
    else printf(" fw=0x%08llx\n", fw);
  }
};
Result R;
unsigned settle_ms = 2000;   // --settle MS: the extra reading after going up

// ---- MOCK: a fake ARC (ArcHost.h MockArc) with a telemetry table and
// the arbiter rule of aiclk_ppm.c (fmin 800, fmax 1350, busy, host fmax,
// a fake thermal cap).  All numbers are FAKE.
struct MockPort : MockArc {
  static constexpr uint32_t FMIN = 800;
  static constexpr uint32_t FMAX = 1350;
  bool busy = false;
  uint32_t host_fmax = 0;       // 0 = arbiter off (boot state)
  uint32_t thermal_cap = FMAX;  // set by the env var MOCK_THERMAL_CAP
  uint32_t mode = 3;            // set by the env var MOCK_MODE
  uint32_t fw_major = 19;       // MOCK_FW=N: bundle N.8.0.0 (18: no 0x23)
  bool no_host_fmax = false;
  uint32_t heartbeat = 1000;
  double temp_c = 36.0;
  MockPort() {
    if (const char* e = getenv("MOCK_THERMAL_CAP"))
      thermal_cap = (uint32_t)atoi(e);
    if (const char* e = getenv("MOCK_MODE")) mode = (uint32_t)atoi(e);
    if (const char* e = getenv("MOCK_TEMP")) temp_c = atof(e);
    if (const char* e = getenv("MOCK_FW")) fw_major = (uint32_t)atoi(e);
    no_host_fmax = fw_major < 19;
    // MOCK_STATE=FILE keeps busy and host fmax from run to run (a fake
    // card that remembers: arcclk_session.sh --mock, mfmxctl --mock)
    if (const char* e = getenv("MOCK_STATE")) {
      if (FILE* f = fopen(e, "r")) {
        unsigned b = 0, h = 0;
        if (fscanf(f, "%u %u", &b, &h) == 2) {
          busy = b != 0;
          host_fmax = h;
        }
        fclose(f);
      }
    }
    set_telemetry({TAG_VCORE, TAG_POWER, TAG_ASIC_TEMP, TAG_AICLK,
                   TAG_HEARTBEAT, TAG_AICLK_LIMIT_MAX, TAG_BUNDLE_VERSION,
                   TAG_CM_FW_VERSION});
  }
  ~MockPort() override {
    if (const char* e = getenv("MOCK_STATE")) {
      if (FILE* f = fopen(e, "w")) {
        fprintf(f, "%u %u\n", busy ? 1u : 0u, host_fmax);
        fclose(f);
      }
    }
  }
  // max over min arbiters, then min over max arbiters
  uint32_t clock() const {
    uint32_t t = busy ? FMAX : FMIN;
    uint32_t cap = FMAX;
    if (host_fmax && host_fmax < cap) cap = host_fmax;
    if (thermal_cap < cap) cap = thermal_cap;
    return t > cap ? cap : t;
  }
  uint32_t tel(unsigned id) override {
    switch (id) {
      case TAG_VCORE: return 740 + (clock() - 800) / 5;
      case TAG_POWER: return 37 + (clock() - 800) / 20;
      case TAG_ASIC_TEMP: return (uint32_t)(int32_t)(temp_c * 65536.0);
      case TAG_AICLK: return clock();
      case TAG_HEARTBEAT: return heartbeat += 2;
      case TAG_AICLK_LIMIT_MAX: return FMAX;
      case TAG_BUNDLE_VERSION: return (fw_major << 24) | (8u << 16);
      case TAG_CM_FW_VERSION: return (fw_major << 16) | (8u << 8);
    }
    return 0;
  }
  uint32_t handle(uint32_t cmd, const uint32_t* rq, uint32_t* rs) override {
    if (cmd == MSG_GET_AICLK) {
      rs[1] = clock();
      rs[2] = mode;
      return 0;
    }
    if (cmd == MSG_SET_ASIC_HOST_FMAX) {
      if (no_host_fmax) return EC_UNKNOWN_MSG;
      if (rq[2] & 1u) {
        host_fmax = 0;
        return 0;
      }
      if (rq[1] < 800 || rq[1] > 1400) return 1;
      host_fmax = rq[1];
      return 0;
    }
    if (cmd == MSG_GO_BUSY || cmd == MSG_GO_LONG_IDLE) {
      busy = cmd == MSG_GO_BUSY;
      return 0;
    }
    return EC_UNKNOWN_MSG;    // anything else (e.g. FORCE) is not modeled
  }
};

struct Card {
  Port& port;
  unsigned q;
  uint32_t qbase = 0;
};

bool get_aiclk(Card& c, uint32_t& mhz, uint32_t& mode) {
  uint32_t r[MSG_WORDS];
  if (!transact(c.port, c.qbase, c.q, MSG_GET_AICLK, 0, 0, r, 2000))
    return false;
  if ((r[0] & 0xff) != 0) {
    printf("  GET_AICLK exit code 0x%x\n", r[0] & 0xff);
    return false;
  }
  mhz = r[1];
  mode = r[2];
  R.mhz = mhz;
  R.mode = mode;
  return true;
}

// One line: GET_AICLK plus the telemetry we care about.
bool snapshot(Card& c, const char* when, uint32_t& mhz, uint32_t& mode,
              Tel& t) {
  if (!get_aiclk(c, mhz, mode)) return false;
  t = read_tel(c.port);
  printf("  %-7s AICLK %u MHz  mode %u (%s)", when, mhz, mode,
         mode_name(mode));
  if (t.ok) {
    printf("  | tel AICLK %u  VCORE %u mV  POWER %u W  TEMP %.2f C"
           "  heartbeat %u",
           t.get(TAG_AICLK) & 0xffffu, t.get(TAG_VCORE), t.get(TAG_POWER),
           t.temp_c(), t.get(TAG_HEARTBEAT));
    if (t.has(TAG_AICLK_LIMIT_MAX)) {
      R.fmax = t.get(TAG_AICLK_LIMIT_MAX) & 0xffffu;
      printf("  fmax %ld", R.fmax);
    }
    if (t.has(TAG_BUNDLE_VERSION)) R.fw = t.get(TAG_BUNDLE_VERSION);
  } else {
    printf("  | telemetry not readable");
  }
  printf("\n");
  return true;
}

// Send one whitelisted message and report its exit code (in *ecp too, if
// given; 0x100 when no answer came).  key: the action's state-changing
// message, whose fate goes into the RESULT LINE's sent=.
bool send(Card& c, const char* what, uint32_t cmd, uint32_t w1,
          uint32_t w2, uint32_t* ecp = nullptr, bool key = false) {
  uint32_t r[MSG_WORDS];
  if (ecp) *ecp = 0x100;
  if (!transact(c.port, c.qbase, c.q, cmd, w1, w2, r, 2000)) {
    // the request may be queued or done: say so (mfmxctl's `clock`
    // keeps such a card marked busy, machine_clock.py)
    printf("  MAYBE SENT %s (0x%02x): no clean answer\n", what, cmd);
    R.result = "noanswer";
    if (key) R.sent = "maybe";
    return false;
  }
  const uint32_t ec = r[0] & 0xff;
  if (ecp) *ecp = ec;
  const char* why = "";
  if (ec == EC_UNKNOWN_MSG)
    why = "  REJECTED: this firmware does not know the message";
  else if (ec)
    why = "  REJECTED by the firmware";
  printf("  sent    %s (0x%02x %u %u): exit code 0x%x%s\n", what, cmd, w1,
         w2, ec, why);
  if (ec) R.result = "rejected";
  else if (key) R.sent = "yes";
  return ec == 0;
}

bool refuse() {
  R.result = "refused";
  return false;
}

// Going up: only with a temperature reading, and under MAX_TEMP_UP_C.
bool cool_enough(const Tel& tb) {
  if (!tb.ok || !tb.has(TAG_ASIC_TEMP)) {
    printf("  REFUSED: no ASIC_TEMP reading; will not go up blind\n");
    return refuse();
  }
  if (tb.temp_c() >= MAX_TEMP_UP_C) {
    printf("  REFUSED: ASIC_TEMP %.2f C >= %.0f C\n", tb.temp_c(),
           MAX_TEMP_UP_C);
    return refuse();
  }
  return true;
}

// Act only on firmware whose source we have read (ERISC_NOTES 9.23):
// GO_BUSY as in bundles 18.8 .. 19.x, host fmax only from 19.8.  The
// bundle word is decoded as bytes high to low (major first); if that
// guess is wrong this refuses, which is the safe way to be wrong.
// Release needs no check: it only takes the clock down.
bool fw_ok(const Tel& tb, Action act) {
  if (act == Action::READ || act == Action::RELEASE) return true;
  if (!tb.ok || !tb.has(TAG_BUNDLE_VERSION)) {
    printf("  REFUSED: firmware version not readable\n");
    return refuse();
  }
  const uint32_t b = tb.get(TAG_BUNDLE_VERSION);
  const uint32_t maj = b >> 24;
  const uint32_t min = (b >> 16) & 0xffu;
  const bool from_18_8 = (maj == 18 && min >= 8) || maj == 19;
  const bool from_19_8 = maj == 19 && min >= 8;
  if (act == Action::BUSY && !from_18_8) {
    printf("  REFUSED: firmware bundle %u.%u (0x%08x) is outside 18.8 .."
           " 19.x, the versions read for GO_BUSY\n", maj, min, b);
    return refuse();
  }
  if (act == Action::AT && !from_19_8) {
    printf("  REFUSED: no host fmax in this firmware (bundle %u.%u, 0x%08x;"
           " needs 19.8 .. 19.x); --busy is the unforced way up\n",
           maj, min, b);
    return refuse();
  }
  return true;
}

bool run_card(Port& port, const char* label, unsigned q, Action act,
              uint32_t target) {
  printf("== %s  (ARC tile NoC0 (%u,%u), queue %u)\n", label, ARC_X, ARC_Y,
         q);
  Card c{port, q};
  if (!find_queues(port, c.qbase, false)) return false;
  uint32_t before = 0, mode = 0;
  Tel tb;
  if (!snapshot(c, "before", before, mode, tb)) return false;
  // Versions as raw words and as bytes high to low (tt-smi shows the
  // QB's bundle 0x12080000 as 18.8.0.0).  Host fmax needs v19.8+.
  if (tb.ok && tb.has(TAG_BUNDLE_VERSION)) {
    const uint32_t b = tb.get(TAG_BUNDLE_VERSION);
    printf("  firmware bundle 0x%08x (%u.%u.%u.%u)", b, b >> 24,
           (b >> 16) & 0xffu, (b >> 8) & 0xffu, b & 0xffu);
    if (tb.has(TAG_CM_FW_VERSION))
      printf("  cm fw 0x%08x", tb.get(TAG_CM_FW_VERSION));
    printf("\n");
  }
  if (act == Action::READ) {
    R.result = "read";
    return true;
  }
  if (!fw_ok(tb, act)) return false;
  if (mode == MODE_FORCED) {
    printf("  REFUSED: the clock is FORCED (not by arcclk, which never"
           " forces); limits are off.  tt-smi -r restarts the ARC.\n");
    return refuse();
  }

  uint32_t fwmax = 0;                     // fwtable Fmax, if telemetry has it
  if (tb.ok && tb.has(TAG_AICLK_LIMIT_MAX))
    fwmax = tb.get(TAG_AICLK_LIMIT_MAX) & 0xffffu;

  if (act == Action::AT) {
    uint32_t limit = OUR_MAX_MHZ;
    if (fwmax != 0 && fwmax < limit) limit = fwmax;
    if (target < OUR_MIN_MHZ || target > limit) {
      printf("  REFUSED: %u MHz is outside [%u, %u]\n", target,
             OUR_MIN_MHZ, limit);
      return refuse();
    }
    if (target > before) {
      if (target - before > MAX_STEP_UP_MHZ) {
        printf("  REFUSED: %u -> %u is more than %u MHz up; step it\n",
               before, target, MAX_STEP_UP_MHZ);
        return refuse();
      }
      if (!cool_enough(tb)) return false;
    }
    // Cap first: busy alone would take the clock to fmax.
    uint32_t ec = 0;
    if (!send(c, "SET_ASIC_HOST_FMAX", MSG_SET_ASIC_HOST_FMAX, target, 0,
              &ec)) {
      if (ec == EC_UNKNOWN_MSG)
        printf("  no host fmax in this firmware (needs v19.8+); --busy"
               " is the unforced way up here\n");
      return false;
    }
    if (!send(c, "AICLK_GO_BUSY", MSG_GO_BUSY, 0, 0, nullptr, true))
      return false;
  } else if (act == Action::BUSY) {
    if (!cool_enough(tb)) return false;
    if (!send(c, "AICLK_GO_BUSY", MSG_GO_BUSY, 0, 0, nullptr, true))
      return false;
  } else {
    // Idle first, then lift the cap: the clock only goes down.
    if (!send(c, "AICLK_GO_LONG_IDLE", MSG_GO_LONG_IDLE, 0, 0, nullptr,
              true))
      return false;
    uint32_t ec = 0;
    if (!send(c, "SET_ASIC_HOST_FMAX restore_default",
              MSG_SET_ASIC_HOST_FMAX, 0, 1, &ec)) {
      if (ec != EC_UNKNOWN_MSG) return false;
      printf("  (no host fmax in this firmware: nothing to restore)\n");
    }
  }

  // Let the PLL and the regulator settle, then read back.
  uint32_t after = 0;
  for (unsigned i = 0; i < 10; ++i) {
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
    if (!get_aiclk(c, after, mode)) return false;
    if (act == Action::AT && after == target) break;
    if (act == Action::BUSY && fwmax != 0 && after == fwmax) break;
  }
  Tel ta;
  if (!snapshot(c, "after", after, mode, ta)) return false;
  if (tb.ok && ta.ok && ta.get(TAG_HEARTBEAT) == tb.get(TAG_HEARTBEAT))
    printf("  WARNING: telemetry heartbeat did not move\n");
  if (act == Action::AT) {
    if (after == target) {
      R.result = "ok";
      printf("  OK: capped at %u MHz and busy, running %u MHz\n", target,
             after);
    } else {
      R.result = "below";
      printf("  BELOW CAP: capped at %u MHz and busy, running %u MHz (a"
             " firmware limit holds it down, or it has not settled)\n",
             target, after);
    }
  } else if (act == Action::BUSY) {
    if (fwmax != 0 && after == fwmax) {
      R.result = "ok";
      printf("  OK: busy, running %u MHz (the firmware fmax)\n", after);
    } else if (after > before) {
      R.result = "below";
      printf("  OK: busy, running %u MHz, under the firmware fmax %u (a"
             " limit holds it, or it has not settled)\n", after, fwmax);
    } else {
      R.result = "notup";
      printf("  NOT UP: busy, but still %u MHz\n", after);
    }
  } else {
    R.result = "released";
    printf("  released: idle, no host cap, running %u MHz\n", after);
  }
  // Going up: one more reading settle_ms later (Liv 2026-12-06).  The
  // 'after' POWER right after the jump read 68-71 W per card on the QB,
  // above the 56-62 W of a running grid: a transient, or what busy with
  // no code draws?  Telemetry moves about once a second.
  if (act != Action::RELEASE && settle_ms) {
    std::this_thread::sleep_for(std::chrono::milliseconds(settle_ms));
    Tel ts;
    uint32_t mhz = 0, m2 = 0;
    if (snapshot(c, "settled", mhz, m2, ts) && ts.ok)
      printf("  settled %u ms later: POWER %u -> %u W\n", settle_ms,
             ta.get(TAG_POWER), ts.get(TAG_POWER));
  }
  return true;
}

void usage() {
  fprintf(stderr,
          "usage: arcclk (--dev N | --mock) [--queue Q] [--settle MS] "
          "[--at MHZ | --busy | --release]\n"
          "  no action: read the clock, mode, VCORE, power and temperature.\n"
          "  --at MHZ: host fmax MHZ then GO_BUSY (%u..%u, at most +%u MHz\n"
          "    per step, up only under %.0f C); every firmware limit stays.\n"
          "    Needs firmware v19.8+ (18.8 has no host fmax).\n"
          "  --busy: GO_BUSY only: the clock goes to the firmware fmax\n"
          "    under every firmware limit (up only under %.0f C).\n"
          "  --release: GO_LONG_IDLE then host fmax off.\n"
          "  --settle MS: after going up, one more reading MS later\n"
          "    (default 2000; 0 under --mock; 0 = none).\n"
          "  Never sends FORCE_AICLK.  Last line: ARCCLK key=value ...\n",
          OUR_MIN_MHZ, OUR_MAX_MHZ, MAX_STEP_UP_MHZ, MAX_TEMP_UP_C,
          MAX_TEMP_UP_C);
}

const char* action_name(Action a) {
  switch (a) {
    case Action::AT: return "at";
    case Action::BUSY: return "busy";
    case Action::RELEASE: return "release";
    default: return "read";
  }
}

// run_card, then the RESULT LINE; the exit code.
int finish(bool ok) {
  if (!ok && !strcmp(R.result, "read")) R.result = "error";
  R.print();
  return ok ? 0 : 1;
}

}  // namespace

int main(int argc, char** argv) {
  int dev = -1;
  unsigned q = 3;
  bool mock = false, settle_set = false;
  int nact = 0;
  Action act = Action::READ;
  uint32_t target = 0;
  for (int i = 1; i < argc; ++i) {
    std::string a = argv[i];
    if (a == "--dev" && i + 1 < argc) {
      dev = atoi(argv[++i]);
    } else if (a == "--queue" && i + 1 < argc) {
      q = (unsigned)atoi(argv[++i]);
    } else if (a == "--at" && i + 1 < argc) {
      char* end = nullptr;
      unsigned long v = strtoul(argv[++i], &end, 10);
      if (!end || *end || v == 0 || v > 100000) {
        usage();
        return 2;
      }
      target = (uint32_t)v;
      act = Action::AT;
      ++nact;
    } else if (a == "--busy") {
      act = Action::BUSY;
      ++nact;
    } else if (a == "--release") {
      act = Action::RELEASE;
      ++nact;
    } else if (a == "--mock") {
      mock = true;
    } else if (a == "--settle" && i + 1 < argc) {
      settle_ms = (unsigned)atoi(argv[++i]);
      settle_set = true;
    } else {
      usage();
      return 2;
    }
  }
  if (nact > 1 || q >= NUM_QUEUES) {
    usage();
    return 2;
  }
  R.action = action_name(act);
  if (mock && !settle_set) settle_ms = 0;   // no waiting in the mock tests
  if (mock) {
    if (getenv("MOCK_NO_OPEN")) {   // as if the device would not open
      fprintf(stderr, "mock: open /dev/tenstorrent/N: Device or resource"
              " busy (MOCK_NO_OPEN)\n");
      return finish(false);
    }
    bool ok;
    {
      MockPort mp;                  // saved (MOCK_STATE) before the line
      printf("MOCK: all numbers below are FAKE\n");
      ok = run_card(mp, "mock card", q, act, target);
      printf("mock doorbells: %u\n", mp.doorbells);
    }
    return finish(ok);
  }
  if (dev < 0) {
    fprintf(stderr, "arcclk talks to a card: name one with --dev N\n");
    return 2;
  }
  bool ok;
  {
    HwPort hp(true);
    std::string err;
    if (!hp.open_dev("/dev/tenstorrent/" + std::to_string(dev), err)) {
      fprintf(stderr, "dev%d: %s\n", dev, err.c_str());
      ok = false;
    } else {
      char label[32];
      snprintf(label, sizeof label, "card %d", dev);
      ok = run_card(hp, label, q, act, target);
    }
  }                                 // windows freed, device closed
  return finish(ok);
}
