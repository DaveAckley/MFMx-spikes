// SPDX-License-Identifier: GPL-3.0-or-later
// arcpeek.cpp -- READ-ONLY look at the Blackhole ARC tile (the System Management Controller): boot status and
// the telemetry table, above all the current AI clock (AICLK).  New tool; changes nothing on the chip.
//
// Built with the MFMx module (srcs/host/arc/CMakeLists.txt); by hand, in this folder:
//   g++ -std=c++17 -O2 -Wall -Wextra -Werror arcpeek.cpp -o arcpeek
//   ./arcpeek                  every card (/dev/tenstorrent/0..15 that opens): status + all telemetry tags
//   ./arcpeek --dev 0 --aiclk  one card, just the clock lines
//   ./arcpeek --mock           fake chip, no hardware (all numbers FAKE; exercises the table walk)
//
// HOW (from tt-kmd blackhole.c and the tt-system-firmware telemetry docs; checked by reading, not yet by running):
//   ARC tile = NoC0 (8,0).  reset-unit scratch registers RESET_SCRATCH(N) = 0x80030400 + 4N:
//     N=2 ARC_BOOT_STATUS (bit0 READY_FOR_MSG, bits2:1 HW_INIT, 1 = started), N=4 ARC_ERROR_STATUS0 (bit1 cable fault),
//     N=11 ARC_MSG_QCB_PTR, N=12 ARC_TELEMETRY_DATA (data base), N=13 ARC_TELEMETRY_PTR (table header).
//   Telemetry table at PTR: word0 version (major = bits 23:16), word1 entry count, then entry_count u32 tag entries
//   from PTR+8: low 16 bits = tag id, high 16 bits = offset in 4-byte units from the data base.  Value = u32 at
//   data_base + 4*offset.  Tag ids from tt-kmd telemetry.h (below).
//   The AICLK word's layout is NOT documented in what we read: we print it raw and, as a HINT only, its low 16 bits
//   (expected to be the current clock in MHz) and high 16 bits.
//   Host window: one 2 MiB tt-kmd TLB per 2 MiB of ARC address space touched (like the ethfwd tools).  READS ONLY:
//   no ARC message is sent, no doorbell, no register written.  RUN IT ONLY ON AN IDLE CARD (no mfmxctl, no other tool):
//   running it beside mfmxctl has NOT been tested (mfmxctl may hold most of the card's 202 TLB windows, and a second
//   opener's effect on a live run is unknown).  The kernel's sysfs files (tt_aiclk, tt_axiclk, tt_arcclk) are safe any time.
#include "ArcHost.h"

namespace {

using namespace arc;

struct TagName { unsigned id; const char* name; };
const TagName TAGS[] = {   // tt-kmd telemetry.h (decimal ids)
  {1, "BOARD_ID"}, {6, "VCORE"}, {7, "POWER"}, {8, "CURRENT"}, {9, "VDD_LIMITS"}, {10, "THM_LIMIT_SHUTDOWN"},
  {11, "ASIC_TEMP"}, {14, "AICLK"}, {15, "AXICLK"}, {16, "ARCCLK"}, {24, "ETH_FW_VERSION"}, {26, "BM_APP_FW_VERSION"},
  {27, "BM_BL_FW_VERSION"}, {28, "FLASH_BUNDLE_VERSION"}, {29, "CM_FW_VERSION"}, {31, "FAN_SPEED"},
  {32, "TIMER_HEARTBEAT"}, {41, "FAN_RPM"}, {55, "TDC_LIMIT_MAX"}, {56, "THM_LIMIT_THROTTLE"}, {58, "TT_FLASH_VERSION"},
  {60, "THERM_TRIP_COUNT"}, {61, "ASIC_ID"}, {63, "AICLK_LIMIT_MAX"}, {64, "TDP_LIMIT_MAX"},
};
const char* tag_name(unsigned id) {
  for (const TagName& t : TAGS) if (t.id == id) return t.name;
  return "?";
}
constexpr unsigned TAG_TIMER_HEARTBEAT = TAG_HEARTBEAT;

// ---- MOCK: a fake ARC with a tiny telemetry table (numbers are FAKE) ----
struct MockPort : Port {
  std::map<uint32_t, uint32_t> m;
  uint32_t hb = 1000;
  MockPort() {
    const uint32_t table = 0x10001000u, data = 0x10001100u;
    m[scratch(SC_BOOT_STATUS)] = 0x1;            // READY_FOR_MSG, HW_INIT not started
    m[scratch(SC_ERROR_STATUS0)] = 0;
    m[scratch(SC_MSG_QCB_PTR)] = 0x10002000u;
    m[scratch(SC_TELEMETRY_DATA)] = data;
    m[scratch(SC_TELEMETRY_PTR)] = table;
    const unsigned ids[] = {1, 14, 32, 63, 11};
    const uint32_t vals[] = {0x00010001u, 800u | (1350u << 16), 0, 1400u, 47u};
    m[table] = 0x00010000u;                       // version 1.0
    m[table + 4] = 5;
    for (unsigned i = 0; i < 5; ++i) { m[table + 8 + 4 * i] = ids[i] | (i << 16); m[data + 4 * i] = vals[i]; }
  }
  bool rd32(uint32_t a, uint32_t& v) override {
    if (a == 0x10001100u + 4 * 2) hb += 100;     // the heartbeat moves
    auto it = m.find(a);
    v = it == m.end() ? 0u : it->second;
    if (a == 0x10001100u + 4 * 2) v = hb;
    return true;
  }
  bool wr32(uint32_t, uint32_t) override { return false; }   // read-only
};

// Walk one card.  aiclk_only: print only the clock lines.
bool peek(Port& port, const char* label, bool aiclk_only) {
  printf("== %s  (ARC tile NoC0 (%u,%u), READ-ONLY)\n", label, ARC_X, ARC_Y);
  uint32_t boot = 0, err0 = 0, qcb = 0, tdata = 0, tptr = 0;
  if (!port.rd32(scratch(SC_BOOT_STATUS), boot) || !port.rd32(scratch(SC_ERROR_STATUS0), err0) ||
      !port.rd32(scratch(SC_MSG_QCB_PTR), qcb) || !port.rd32(scratch(SC_TELEMETRY_DATA), tdata) ||
      !port.rd32(scratch(SC_TELEMETRY_PTR), tptr))
    return false;
  if (boot == 0xFFFFFFFFu) { printf("  ARC_BOOT_STATUS reads all ones: the ARC is not answering (card hung or in reset?)\n"); return false; }
  if (!aiclk_only) {
    printf("  ARC_BOOT_STATUS   0x%08x  ready_for_msg=%u hw_init=%u%s\n", boot, boot & 1u, (boot >> 1) & 3u,
           ((boot >> 1) & 3u) == 1u ? " (STARTED: firmware still initialising)" : "");
    printf("  ARC_ERROR_STATUS0 0x%08x%s\n", err0, (err0 & 2u) ? "  (CABLE FAULT bit set)" : "");
    printf("  ARC_MSG_QCB_PTR   0x%08x   ARC_TELEMETRY_DATA 0x%08x   ARC_TELEMETRY_PTR 0x%08x\n", qcb, tdata, tptr);
  }
  uint32_t ver = 0;
  std::vector<TelEnt> ents;
  std::string why;
  if (!walk_telemetry(port, tdata, tptr, ver, ents, why)) { printf("  %s; stopping\n", why.c_str()); return false; }
  if (!aiclk_only) printf("  telemetry table: version 0x%08x (major %u)  entries %zu\n", ver, (ver >> 16) & 0xff, ents.size());
  bool saw_aiclk = false;
  for (const TelEnt& e : ents) {
    bool clock = e.id == TAG_AICLK || e.id == TAG_AICLK_LIMIT_MAX;
    if (aiclk_only && !clock) continue;
    printf("  tag %3u %-22s offset %3u  raw 0x%08x = %u", e.id, tag_name(e.id), e.off, e.val, e.val);
    if (e.id == TAG_AICLK) {
      saw_aiclk = true;
      printf("   [hint: low16 = %u (MHz?), high16 = %u]", e.val & 0xffff, e.val >> 16);
    }
    printf("\n");
  }
  if (!aiclk_only) {   // is the ARC alive?  The heartbeat tag should move.
    for (const TelEnt& e : ents) if (e.id == TAG_TIMER_HEARTBEAT) {
      uint32_t a = 0, b = 0;
      port.rd32(tdata + 4u * e.off, a);
      std::this_thread::sleep_for(std::chrono::milliseconds(200));
      port.rd32(tdata + 4u * e.off, b);
      printf("  heartbeat %u -> %u over 200 ms: %s\n", a, b, a != b ? "ARC alive" : "NOT MOVING");
    }
  }
  if (!saw_aiclk) printf("  (no AICLK tag in this table)\n");
  return true;
}

void usage() {
  fprintf(stderr, "usage: arcpeek [--dev N] [--aiclk] [--mock]\n"
                  "  READ-ONLY: boot status and telemetry of the Blackhole ARC tile; --aiclk prints only the clock tags.\n");
}

}  // namespace

int main(int argc, char** argv) {
  int dev = -1;
  bool aiclk = false, mock = false;
  for (int i = 1; i < argc; ++i) {
    std::string a = argv[i];
    if (a == "--dev" && i + 1 < argc) dev = atoi(argv[++i]);
    else if (a == "--aiclk") aiclk = true;
    else if (a == "--mock") mock = true;
    else { usage(); return 2; }
  }
  if (mock) {
    MockPort mp;
    printf("MOCK: all numbers below are FAKE\n");
    return peek(mp, "mock card", aiclk) ? 0 : 1;
  }
  int done = 0, bad = 0;
  for (int d = 0; d < 16; ++d) {
    if (dev >= 0 && d != dev) continue;
    HwPort hp(false);                 // read-only: every write refused
    std::string err;
    if (!hp.open_dev("/dev/tenstorrent/" + std::to_string(d), err)) {
      if (dev >= 0) { fprintf(stderr, "dev%d: %s\n", d, err.c_str()); ++bad; }
      continue;
    }
    char label[32];
    snprintf(label, sizeof label, "card %d", d);
    if (peek(hp, label, aiclk)) ++done; else ++bad;
  }
  if (done == 0 && bad == 0) fprintf(stderr, "no Blackhole cards found under /dev/tenstorrent\n");
  return (done > 0 && bad == 0) ? 0 : 1;
}
