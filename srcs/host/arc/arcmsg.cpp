// SPDX-License-Identifier: GPL-3.0-or-later
// arcmsg.cpp -- send ONE harmless message to the Blackhole ARC tile (the
// System Management Controller) through its host message queue, and print
// the reply.  (arcpeek stays strictly read-only.)
//
// Built with the MFMx module (srcs/host/arc/CMakeLists.txt).  By hand, in
// this folder:
//   g++ -std=c++17 -O2 -Wall -Wextra -Werror arcmsg.cpp -o arcmsg
//   ./arcmsg --dev 0            TEST (0x90) then GET_AICLK (0x34), card 0
//   ./arcmsg --dev 0 --test     only the transport check (value + 1 echo)
//   ./arcmsg --dev 0 --aiclk    only GET_AICLK
//   ./arcmsg --mock             fake ARC with a queue processor, no hardware
//
// SAFETY.  The commands are a WHITELIST of two, both side-effect free in
// the firmware source (tt-zephyr-platforms, msgqueue.c, aiclk_ppm.c):
//   TEST      0x90  reply data[1] = request value + 1
//   GET_AICLK 0x34  reply data[1] = AICLK in MHz, data[2] = clock mode
//                   (1 uncontrolled, 2 PPM forced, 3 PPM unforced)
// There is deliberately NO way to send FORCE_AICLK, GO_BUSY or anything
// else from this tool: a change tool gets its own new name (arcclk).
// Nothing else may be sending ARC messages to the card meanwhile; queue 3
// by default (--queue N).  The queue protocol: ArcHost.h.
#include "ArcHost.h"

namespace {

using namespace arc;

// The whitelist.  Nothing else can be sent by this tool.
constexpr uint32_t MSG_GET_AICLK = 0x34;
constexpr uint32_t MSG_TEST = 0x90;

// ---- MOCK: a fake ARC (ArcHost.h MockArc).  All numbers are FAKE
// (AICLK 800, mode 3).
struct MockPort : MockArc {
  uint32_t serial = 0;
  uint32_t handle(uint32_t cmd, const uint32_t* rq, uint32_t* rs) override {
    if (cmd == MSG_TEST) {
      rs[1] = rq[1] + 1;
      rs[2] = ++serial;
      return 0;
    }
    if (cmd == MSG_GET_AICLK) {
      rs[1] = 800;
      rs[2] = 3;
      return 0;
    }
    return EC_UNKNOWN_MSG;
  }
};

bool run_card(Port& port, const char* label, unsigned q, bool do_test,
              bool do_aiclk) {
  printf("== %s  (ARC tile NoC0 (%u,%u), queue %u)\n", label, ARC_X, ARC_Y,
         q);
  uint32_t qbase = 0;
  if (!find_queues(port, qbase, true)) return false;
  uint32_t resp[MSG_WORDS];
  if (do_test) {
    const uint32_t v = 0x1234u;
    if (!transact(port, qbase, q, MSG_TEST, v, 0, resp, 2000)) return false;
    printf("  TEST      status 0x%08x  data[1]=0x%x (sent 0x%x, want +1)"
           "  data[2]=%u  %s\n",
           resp[0], resp[1], v, resp[2],
           resp[1] == v + 1 ? "TRANSPORT OK" : "MISMATCH");
    if (resp[1] != v + 1) return false;
  }
  if (do_aiclk) {
    if (!transact(port, qbase, q, MSG_GET_AICLK, 0, 0, resp, 2000))
      return false;
    printf("  GET_AICLK status 0x%08x  AICLK %u MHz  mode %u (%s)\n",
           resp[0], resp[1], resp[2], mode_name(resp[2]));
    if ((resp[0] & 0xff) != 0) printf("  nonzero exit code\n");
  }
  return true;
}

void usage() {
  fprintf(stderr,
          "usage: arcmsg [--dev N] [--queue Q] [--test] [--aiclk] [--mock]\n"
          "  sends only TEST and/or GET_AICLK (both harmless); default "
          "both.\n  No other ARC message traffic meanwhile.\n");
}

}  // namespace

int main(int argc, char** argv) {
  int dev = -1;
  unsigned q = 3;
  bool do_test = false, do_aiclk = false, mock = false;
  for (int i = 1; i < argc; ++i) {
    std::string a = argv[i];
    if (a == "--dev" && i + 1 < argc) dev = atoi(argv[++i]);
    else if (a == "--queue" && i + 1 < argc) q = (unsigned)atoi(argv[++i]);
    else if (a == "--test") do_test = true;
    else if (a == "--aiclk") do_aiclk = true;
    else if (a == "--mock") mock = true;
    else {
      usage();
      return 2;
    }
  }
  if (!do_test && !do_aiclk) do_test = do_aiclk = true;
  if (q >= NUM_QUEUES) {
    usage();
    return 2;
  }
  if (mock) {
    MockPort mp;
    printf("MOCK: all numbers below are FAKE\n");
    bool ok = run_card(mp, "mock card", q, do_test, do_aiclk);
    printf("mock doorbells: %u\n", mp.doorbells);
    return ok ? 0 : 1;
  }
  if (dev < 0) {
    fprintf(stderr, "arcmsg writes to the card: name one with --dev N\n");
    return 2;
  }
  HwPort hp(true);
  std::string err;
  if (!hp.open_dev("/dev/tenstorrent/" + std::to_string(dev), err)) {
    fprintf(stderr, "dev%d: %s\n", dev, err.c_str());
    return 1;
  }
  char label[32];
  snprintf(label, sizeof label, "card %d", dev);
  return run_card(hp, label, q, do_test, do_aiclk) ? 0 : 1;
}
