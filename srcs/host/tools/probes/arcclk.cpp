// SPDX-License-Identifier: GPL-3.0-or-later
// arcclk.cpp -- run the Blackhole AI clock (AICLK) faster WITHOUT forcing
// it: cap it with the host fmax limit, then tell the firmware we are busy.
// Every firmware limit (thermal, TDP, TDC, voltage, droop) stays in
// charge and can still pull the clock down.  arcpeek stays read-only and
// arcmsg stays TEST + GET_AICLK.  ERISC_NOTES 9.23.
//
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
// SAFETY.  One action per run, on ONE named card.  RUN IT ONLY ON AN IDLE
// CARD (no mfmxctl, no tt-smi, no other tool): the kernel and tt-smi use
// the same message queues and there is no locking; queue 3 by default.
// --at MHZ is refused unless MHZ is in [800, min(1350, telemetry
// AICLK_LIMIT_MAX)], at most 250 above the clock read just before (step
// 1000, 1200, 1300; down is always allowed) and, going up, ASIC_TEMP is
// under 60 C.  The cap is sent FIRST and GO_BUSY only if the cap was
// accepted, so the clock never passes the cap (busy alone means fmax).
// --at and --busy act only on firmware bundles whose source was read
// (fw_ok: busy 18.8 .. 19.x, host fmax 19.8 .. 19.x); --release always.
// A chip reset (tt-smi -r) very likely restarts the ARC and so undoes
// both (ERISC_NOTES 9.24): check with a plain read afterwards.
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
// Queue protocol and layout: as in arcmsg.cpp (ERISC_NOTES 9.18).
// Telemetry: as in arcpeek.cpp (ERISC_NOTES 9.17).
#pragma GCC diagnostic ignored "-Wunused-function"
#include <cerrno>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <thread>
#include <vector>

#include <fcntl.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

namespace {

// ---- tt-kmd ioctl ABI (as in arcmsg.cpp) ----
constexpr unsigned TT_IOCTL_GET_DEVICE_INFO = 0xFA00;
constexpr unsigned TT_IOCTL_ALLOCATE_TLB    = 0xFA0B;
constexpr unsigned TT_IOCTL_FREE_TLB        = 0xFA0C;
constexpr unsigned TT_IOCTL_CONFIGURE_TLB   = 0xFA0D;

struct tt_get_device_info_in  { uint32_t output_size_bytes; };
struct tt_get_device_info_out {
  uint32_t output_size_bytes;
  uint16_t vendor_id, device_id, subsystem_vendor_id, subsystem_id;
  uint16_t bus_dev_fn;
  uint16_t max_dma_buf_size_log2;
  uint16_t pci_domain;
};
struct tt_get_device_info {
  tt_get_device_info_in in;
  tt_get_device_info_out out;
};
struct tt_allocate_tlb_in  { uint64_t size; uint64_t reserved; };
struct tt_allocate_tlb_out {
  uint32_t id;
  uint32_t reserved0;
  uint64_t mmap_offset_uc;
  uint64_t mmap_offset_wc;
  uint64_t reserved1;
};
struct tt_allocate_tlb { tt_allocate_tlb_in in; tt_allocate_tlb_out out; };
struct tt_free_tlb_in  { uint32_t id; };
struct tt_free_tlb_out { };
struct tt_free_tlb { tt_free_tlb_in in; tt_free_tlb_out out; };
struct tt_noc_tlb_config {
  uint64_t addr;
  uint16_t x_end, y_end, x_start, y_start;
  uint8_t noc, mcast, ordering, linked, static_vc;
  uint8_t reserved0[3];
  uint32_t reserved1[2];
};
struct tt_configure_tlb_in  { uint32_t id; tt_noc_tlb_config config; };
struct tt_configure_tlb_out { uint64_t reserved; };
struct tt_configure_tlb {
  tt_configure_tlb_in in;
  tt_configure_tlb_out out;
};

constexpr uint16_t PCI_VENDOR_TENSTORRENT = 0x1E52;
constexpr uint16_t PCI_DEVICE_BLACKHOLE   = 0xB140;
constexpr uint64_t TLB_SIZE = 1ull << 21;
constexpr uint64_t TLB_MASK = TLB_SIZE - 1;

constexpr unsigned ARC_X = 8;
constexpr unsigned ARC_Y = 0;
constexpr uint32_t RESET_SCRATCH_BASE = 0x80030400u;
inline uint32_t scratch(unsigned n) { return RESET_SCRATCH_BASE + 4u * n; }
constexpr unsigned SC_BOOT_STATUS = 2;
constexpr unsigned SC_MSG_QCB_PTR = 11;
constexpr unsigned SC_TELEMETRY_DATA = 12;
constexpr unsigned SC_TELEMETRY_PTR = 13;
constexpr uint32_t ARC_MSI_FIFO = 0x800B0000u;

constexpr unsigned NUM_QUEUES = 4;
constexpr unsigned QUEUE_SLOTS = 4;
constexpr unsigned PTR_WRAP = 2 * QUEUE_SLOTS;
constexpr unsigned MSG_WORDS = 8;
constexpr unsigned Q_HDR_WORDS = 8;
constexpr unsigned Q_WORDS = Q_HDR_WORDS + 2 * QUEUE_SLOTS * MSG_WORDS;
constexpr unsigned H_REQ_WPTR = 0;    // host writes
constexpr unsigned H_RESP_RPTR = 1;   // host writes
constexpr unsigned H_REQ_RPTR = 4;    // ARC writes
constexpr unsigned H_RESP_WPTR = 5;   // ARC writes
constexpr unsigned H_SERIAL = 6;      // ARC writes

// The whitelist.  Nothing else can be sent by this tool (no FORCE_AICLK).
constexpr uint32_t MSG_SET_ASIC_HOST_FMAX = 0x23;
constexpr uint32_t MSG_GET_AICLK = 0x34;
constexpr uint32_t MSG_GO_BUSY = 0x52;
constexpr uint32_t MSG_GO_LONG_IDLE = 0x54;

constexpr uint32_t MODE_FORCED = 2;   // GET_AICLK data[2]
constexpr uint32_t EC_UNKNOWN_MSG = 0xff;   //< msgqueue.c MSG_ERROR_REPLY

// Telemetry tags (tt-kmd telemetry.h, as in arcpeek.cpp).
constexpr unsigned TAG_VCORE = 6;
constexpr unsigned TAG_POWER = 7;
constexpr unsigned TAG_ASIC_TEMP = 11;
constexpr unsigned TAG_AICLK = 14;
constexpr unsigned TAG_BUNDLE_VERSION = 28;   //< FLASH_BUNDLE_VERSION
constexpr unsigned TAG_CM_FW_VERSION = 29;    //< the ARC firmware itself
constexpr unsigned TAG_HEARTBEAT = 32;
constexpr unsigned TAG_AICLK_LIMIT_MAX = 63;

// Our own limits (the firmware's host fmax range is 800..1400).
constexpr uint32_t OUR_MIN_MHZ = 800;
constexpr uint32_t OUR_MAX_MHZ = 1350;
constexpr uint32_t MAX_STEP_UP_MHZ = 250;
constexpr double MAX_TEMP_UP_C = 60.0;

struct Port {
  virtual ~Port() {}
  virtual bool rd32(uint32_t addr, uint32_t& v) = 0;
  virtual bool wr32(uint32_t addr, uint32_t v) = 0;
};

struct HwPort : Port {
  struct Win {
    uint64_t base;
    uint32_t id;
    volatile uint8_t* p;
  };
  int fd = -1;
  std::vector<Win> wins;
  std::string lasterr;
  bool open_dev(const std::string& path, std::string& err) {
    fd = ::open(path.c_str(), O_RDWR | O_CLOEXEC);
    if (fd < 0) {
      err = "open " + path + ": " + strerror(errno);
      return false;
    }
    tt_get_device_info di;
    memset(&di, 0, sizeof di);
    di.in.output_size_bytes = sizeof di.out;
    if (ioctl(fd, TT_IOCTL_GET_DEVICE_INFO, &di) < 0) {
      err = "GET_DEVICE_INFO failed";
      return false;
    }
    if (di.out.vendor_id != PCI_VENDOR_TENSTORRENT ||
        di.out.device_id != PCI_DEVICE_BLACKHOLE) {
      err = "not a Blackhole";
      return false;
    }
    return true;
  }
  ~HwPort() override {
    for (Win& w : wins) {
      munmap((void*)w.p, TLB_SIZE);
      tt_free_tlb ft;
      memset(&ft, 0, sizeof ft);
      ft.in.id = w.id;
      (void)ioctl(fd, TT_IOCTL_FREE_TLB, &ft);
    }
    if (fd >= 0) ::close(fd);
  }
  volatile uint32_t* map(uint32_t a, std::string& err) {
    if (a & 3u) {
      err = "unaligned address";
      return nullptr;
    }
    uint64_t base = (uint64_t)a & ~TLB_MASK;
    uint32_t off = (uint32_t)((uint64_t)a & TLB_MASK);
    for (Win& w : wins)
      if (w.base == base) return (volatile uint32_t*)(w.p + off);
    if (wins.size() >= 4) {
      err = "too many windows";
      return nullptr;
    }
    tt_allocate_tlb at;
    memset(&at, 0, sizeof at);
    at.in.size = TLB_SIZE;
    if (ioctl(fd, TT_IOCTL_ALLOCATE_TLB, &at) < 0) {
      err = std::string("ALLOCATE_TLB: ") + strerror(errno) +
            " (all the card's TLB windows in use, e.g. by mfmxctl?)";
      return nullptr;
    }
    void* p = mmap(nullptr, TLB_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED,
                   fd, (off_t)at.out.mmap_offset_uc);
    if (p == MAP_FAILED) {
      err = std::string("mmap: ") + strerror(errno);
      return nullptr;
    }
    tt_configure_tlb c;
    memset(&c, 0, sizeof c);
    c.in.id = at.out.id;
    c.in.config.addr = base;
    c.in.config.x_start = ARC_X;
    c.in.config.x_end = ARC_X;
    c.in.config.y_start = ARC_Y;
    c.in.config.y_end = ARC_Y;
    c.in.config.noc = 0;
    c.in.config.mcast = 0;
    c.in.config.ordering = 1;   // strict
    if (ioctl(fd, TT_IOCTL_CONFIGURE_TLB, &c) < 0) {
      err = std::string("CONFIGURE_TLB: ") + strerror(errno);
      return nullptr;
    }
    wins.push_back({base, at.out.id, (volatile uint8_t*)p});
    return (volatile uint32_t*)((volatile uint8_t*)p + off);
  }
  bool rd32(uint32_t a, uint32_t& v) override {
    volatile uint32_t* p = map(a, lasterr);
    if (!p) {
      fprintf(stderr, "  read 0x%08x failed: %s\n", a, lasterr.c_str());
      return false;
    }
    v = *p;
    return true;
  }
  bool wr32(uint32_t a, uint32_t v) override {
    volatile uint32_t* p = map(a, lasterr);
    if (!p) {
      fprintf(stderr, "  write 0x%08x failed: %s\n", a, lasterr.c_str());
      return false;
    }
    *p = v;
    return true;
  }
};

// ---- MOCK: a fake ARC with the queue layout, a telemetry table and the
// arbiter rule of aiclk_ppm.c (fmin 800, fmax 1350, busy, host fmax,
// a fake thermal cap).  All numbers are FAKE.
struct MockPort : Port {
  static constexpr uint32_t QCB = 0x10017a00u;
  static constexpr uint32_t QBASE = 0x10017b00u;
  static constexpr uint32_t TTABLE = 0x10030000u;
  static constexpr uint32_t TDATA = 0x10031000u;
  static constexpr uint32_t FMIN = 800;
  static constexpr uint32_t FMAX = 1350;
  std::map<uint32_t, uint32_t> m;
  unsigned doorbells = 0;
  bool busy = false;
  uint32_t host_fmax = 0;       // 0 = arbiter off (boot state)
  uint32_t thermal_cap = FMAX;  // set by the env var MOCK_THERMAL_CAP
  uint32_t mode = 3;            // set by the env var MOCK_MODE
  uint32_t fw_major = 19;       // MOCK_FW=N: bundle N.8.0.0 (18: no 0x23)
  bool no_host_fmax = false;
  uint32_t heartbeat = 1000;
  double temp_c = 36.0;
  static constexpr unsigned TEL_IDS[] = {
      TAG_VCORE, TAG_POWER, TAG_ASIC_TEMP, TAG_AICLK, TAG_HEARTBEAT,
      TAG_AICLK_LIMIT_MAX, TAG_BUNDLE_VERSION, TAG_CM_FW_VERSION};
  MockPort() {
    if (const char* e = getenv("MOCK_THERMAL_CAP"))
      thermal_cap = (uint32_t)atoi(e);
    if (const char* e = getenv("MOCK_MODE")) mode = (uint32_t)atoi(e);
    if (const char* e = getenv("MOCK_TEMP")) temp_c = atof(e);
    if (const char* e = getenv("MOCK_FW")) fw_major = (uint32_t)atoi(e);
    no_host_fmax = fw_major < 19;
    // MOCK_STATE=FILE keeps busy and host fmax from run to run (a fake
    // card that remembers, for arcclk_session.sh MOCK=1)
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
    m[scratch(SC_BOOT_STATUS)] = 0x5;     // ready_for_msg, hw_init 2
    m[scratch(SC_MSG_QCB_PTR)] = QCB;
    m[QCB] = QBASE;
    m[QCB + 4] = QUEUE_SLOTS | (NUM_QUEUES << 8);
    m[scratch(SC_TELEMETRY_PTR)] = TTABLE;
    m[scratch(SC_TELEMETRY_DATA)] = TDATA;
    const unsigned n = sizeof TEL_IDS / sizeof TEL_IDS[0];
    m[TTABLE] = 0x100;
    m[TTABLE + 4] = n;
    for (unsigned i = 0; i < n; ++i)
      m[TTABLE + 8 + 4 * i] = TEL_IDS[i] | ((i + 3) << 16);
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
  uint32_t tel(unsigned id) {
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
  uint32_t get(uint32_t a) {
    const unsigned n = sizeof TEL_IDS / sizeof TEL_IDS[0];
    for (unsigned i = 0; i < n; ++i)
      if (a == TDATA + 4 * (i + 3)) return tel(TEL_IDS[i]);
    auto it = m.find(a);
    return it == m.end() ? 0u : it->second;
  }
  uint32_t handle(uint32_t cmd, const uint32_t* rq, uint32_t* rs) {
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
    return 0xff;              // anything else (e.g. FORCE) is not modeled
  }
  void process() {
    for (unsigned q = 0; q < NUM_QUEUES; ++q) {
      uint32_t b = QBASE + 4u * Q_WORDS * q;
      uint32_t reqw = get(b + 4 * H_REQ_WPTR);
      uint32_t reqr = get(b + 4 * H_REQ_RPTR);
      uint32_t resw = get(b + 4 * H_RESP_WPTR);
      while (reqw != reqr) {
        uint32_t rq = b + 4 * (Q_HDR_WORDS +
                               (reqr % QUEUE_SLOTS) * MSG_WORDS);
        uint32_t rs = b + 4 * (Q_HDR_WORDS + QUEUE_SLOTS * MSG_WORDS +
                               (resw % QUEUE_SLOTS) * MSG_WORDS);
        uint32_t w[MSG_WORDS];
        for (unsigned i = 0; i < MSG_WORDS; ++i) w[i] = get(rq + 4 * i);
        uint32_t r[MSG_WORDS] = {0};
        r[0] = handle(w[0] & 0xff, w, r);
        for (unsigned i = 0; i < MSG_WORDS; ++i) m[rs + 4 * i] = r[i];
        reqr = (reqr + 1) % PTR_WRAP;
        resw = (resw + 1) % PTR_WRAP;
        m[b + 4 * H_SERIAL] = get(b + 4 * H_SERIAL) + 1;
      }
      m[b + 4 * H_REQ_RPTR] = reqr;
      m[b + 4 * H_RESP_WPTR] = resw;
    }
  }
  bool rd32(uint32_t a, uint32_t& v) override {
    v = get(a);
    return true;
  }
  bool wr32(uint32_t a, uint32_t v) override {
    if (a == ARC_MSI_FIFO) {
      ++doorbells;
      process();
      return true;
    }
    m[a] = v;
    return true;
  }
};
constexpr unsigned MockPort::TEL_IDS[];

bool plausible_ptr(uint32_t p) {
  return p != 0 && p != 0xFFFFFFFFu && (p & 3u) == 0;
}

// Send one request (word 0 low byte = command, words 1 and 2 = w1, w2) on
// queue q and collect the response.  Refuses to touch a queue that is not
// empty.  (As arcmsg.cpp, plus word 2.)
bool transact(Port& port, uint32_t qbase, unsigned q, uint32_t cmd,
              uint32_t w1, uint32_t w2, uint32_t resp[MSG_WORDS],
              unsigned timeout_ms) {
  const uint32_t b = qbase + 4u * Q_WORDS * q;
  uint32_t reqw = 0, reqr = 0, resw = 0, resr = 0;
  if (!port.rd32(b + 4 * H_REQ_WPTR, reqw) ||
      !port.rd32(b + 4 * H_REQ_RPTR, reqr) ||
      !port.rd32(b + 4 * H_RESP_WPTR, resw) ||
      !port.rd32(b + 4 * H_RESP_RPTR, resr))
    return false;
  if (reqw >= PTR_WRAP || reqr >= PTR_WRAP || resw >= PTR_WRAP ||
      resr >= PTR_WRAP) {
    printf("  queue %u pointers out of range (%u %u %u %u); stop\n", q,
           reqw, reqr, resw, resr);
    return false;
  }
  if (reqw != reqr || resw != resr) {
    printf("  queue %u is not empty (someone else is using it?); stop\n", q);
    return false;
  }
  const uint32_t rq =
      b + 4 * (Q_HDR_WORDS + (reqw % QUEUE_SLOTS) * MSG_WORDS);
  for (unsigned i = 0; i < MSG_WORDS; ++i) {
    uint32_t w = i == 0 ? cmd : i == 1 ? w1 : i == 2 ? w2 : 0u;
    if (!port.wr32(rq + 4 * i, w)) return false;
  }
  uint32_t nw = (reqw + 1) % PTR_WRAP;
  uint32_t back = 0;
  if (!port.wr32(b + 4 * H_REQ_WPTR, nw) ||
      !port.rd32(b + 4 * H_REQ_WPTR, back))   // read-back orders the doorbell
    return false;
  if (back != nw) {
    printf("  req wptr read back %u, wanted %u; stop\n", back, nw);
    return false;
  }
  if (!port.wr32(ARC_MSI_FIFO, 0)) return false;
  const auto t0 = std::chrono::steady_clock::now();
  for (;;) {
    uint32_t w = 0;
    if (!port.rd32(b + 4 * H_RESP_WPTR, w)) return false;
    if (w != resr) break;
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(
                  std::chrono::steady_clock::now() - t0).count();
    if (ms > (long)timeout_ms) {
      printf("  no response after %u ms (request left queued)\n",
             timeout_ms);
      return false;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(1));
  }
  const uint32_t rs = b + 4 * (Q_HDR_WORDS + QUEUE_SLOTS * MSG_WORDS +
                               (resr % QUEUE_SLOTS) * MSG_WORDS);
  for (unsigned i = 0; i < MSG_WORDS; ++i)
    if (!port.rd32(rs + 4 * i, resp[i])) return false;
  if (!port.wr32(b + 4 * H_RESP_RPTR, (resr + 1) % PTR_WRAP)) return false;
  return true;
}

// ---- telemetry (as in arcpeek.cpp) ----
struct Tel {
  bool ok = false;
  std::map<unsigned, uint32_t> v;
  uint32_t get(unsigned id) const {
    auto it = v.find(id);
    return it == v.end() ? 0u : it->second;
  }
  bool has(unsigned id) const { return v.count(id) != 0; }
  double temp_c() const {
    return (double)(int32_t)get(TAG_ASIC_TEMP) / 65536.0;
  }
};

Tel read_tel(Port& port) {
  Tel t;
  uint32_t data = 0, table = 0, count = 0;
  if (!port.rd32(scratch(SC_TELEMETRY_DATA), data) ||
      !port.rd32(scratch(SC_TELEMETRY_PTR), table))
    return t;
  if (!plausible_ptr(data) || !plausible_ptr(table)) return t;
  if (!port.rd32(table + 4, count) || count == 0 || count > 256) return t;
  for (uint32_t i = 0; i < count; ++i) {
    uint32_t e = 0;
    if (!port.rd32(table + 8 + 4 * i, e)) return t;
    unsigned id = e & 0xffffu;
    unsigned off = e >> 16;
    if (id != TAG_VCORE && id != TAG_POWER && id != TAG_ASIC_TEMP &&
        id != TAG_AICLK && id != TAG_HEARTBEAT &&
        id != TAG_AICLK_LIMIT_MAX && id != TAG_BUNDLE_VERSION &&
        id != TAG_CM_FW_VERSION)
      continue;
    uint32_t val = 0;
    if (!port.rd32(data + 4 * off, val)) return t;
    t.v[id] = val;
  }
  t.ok = true;
  return t;
}

const char* mode_name(uint32_t m) {
  static const char* const MODE[] = {"?", "uncontrolled", "PPM forced",
                                     "PPM unforced"};
  return m < 4 ? MODE[m] : "?";
}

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
    if (t.has(TAG_AICLK_LIMIT_MAX))
      printf("  fmax %u", t.get(TAG_AICLK_LIMIT_MAX) & 0xffffu);
  } else {
    printf("  | telemetry not readable");
  }
  printf("\n");
  return true;
}

// Send one whitelisted message and report its exit code (in *ecp too, if
// given; 0x100 when no answer came).
bool send(Card& c, const char* what, uint32_t cmd, uint32_t w1,
          uint32_t w2, uint32_t* ecp = nullptr) {
  uint32_t r[MSG_WORDS];
  if (ecp) *ecp = 0x100;
  if (!transact(c.port, c.qbase, c.q, cmd, w1, w2, r, 2000)) {
    // the request may be queued or done: say so (mfmxctl's `clock`
    // keeps such a card marked busy, machine_clock.py)
    printf("  MAYBE SENT %s (0x%02x): no clean answer\n", what, cmd);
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
  return ec == 0;
}

// Going up: only with a temperature reading, and under MAX_TEMP_UP_C.
bool cool_enough(const Tel& tb) {
  if (!tb.ok || !tb.has(TAG_ASIC_TEMP)) {
    printf("  REFUSED: no ASIC_TEMP reading; will not go up blind\n");
    return false;
  }
  if (tb.temp_c() >= MAX_TEMP_UP_C) {
    printf("  REFUSED: ASIC_TEMP %.2f C >= %.0f C\n", tb.temp_c(),
           MAX_TEMP_UP_C);
    return false;
  }
  return true;
}

enum class Action { READ, AT, BUSY, RELEASE };

// Act only on firmware whose source we have read (ERISC_NOTES 9.23):
// GO_BUSY as in bundles 18.8 .. 19.x, host fmax only from 19.8.  The
// bundle word is decoded as bytes high to low (major first); if that
// guess is wrong this refuses, which is the safe way to be wrong.
// Release needs no check: it only takes the clock down.
bool fw_ok(const Tel& tb, Action act) {
  if (act == Action::READ || act == Action::RELEASE) return true;
  if (!tb.ok || !tb.has(TAG_BUNDLE_VERSION)) {
    printf("  REFUSED: firmware version not readable\n");
    return false;
  }
  const uint32_t b = tb.get(TAG_BUNDLE_VERSION);
  const uint32_t maj = b >> 24;
  const uint32_t min = (b >> 16) & 0xffu;
  const bool from_18_8 = (maj == 18 && min >= 8) || maj == 19;
  const bool from_19_8 = maj == 19 && min >= 8;
  if (act == Action::BUSY && !from_18_8) {
    printf("  REFUSED: firmware bundle %u.%u (0x%08x) is outside 18.8 .."
           " 19.x, the versions read for GO_BUSY\n", maj, min, b);
    return false;
  }
  if (act == Action::AT && !from_19_8) {
    printf("  REFUSED: no host fmax in this firmware (bundle %u.%u, 0x%08x;"
           " needs 19.8 .. 19.x); --busy is the unforced way up\n",
           maj, min, b);
    return false;
  }
  return true;
}

bool run_card(Port& port, const char* label, unsigned q, Action act,
              uint32_t target) {
  printf("== %s  (ARC tile NoC0 (%u,%u), queue %u)\n", label, ARC_X, ARC_Y,
         q);
  uint32_t boot = 0, info = 0;
  if (!port.rd32(scratch(SC_BOOT_STATUS), boot) ||
      !port.rd32(scratch(SC_MSG_QCB_PTR), info))
    return false;
  if (boot == 0xFFFFFFFFu || !(boot & 1u)) {
    printf("  ARC_BOOT_STATUS 0x%08x: not ready for messages; stop\n", boot);
    return false;
  }
  if (!plausible_ptr(info)) {
    printf("  queue info pointer 0x%08x looks invalid; stop\n", info);
    return false;
  }
  Card c{port, q};
  uint32_t geom = 0;
  if (!port.rd32(info, c.qbase) || !port.rd32(info + 4, geom)) return false;
  if (!plausible_ptr(c.qbase) ||
      geom != (QUEUE_SLOTS | (NUM_QUEUES << 8))) {
    printf("  geometry 0x%08x is not 4 queues of 4 slots; stop\n", geom);
    return false;
  }
  uint32_t before = 0, mode = 0;
  Tel tb;
  if (!snapshot(c, "before", before, mode, tb)) return false;
  // Versions as raw words and as bytes high to low (tt-smi shows the
  // QB's bundle as 18.8.0.0; that the word is 0x12080000 is our guess
  // until the first hardware read).  Host fmax needs firmware v19.8+.
  if (tb.ok && tb.has(TAG_BUNDLE_VERSION)) {
    const uint32_t b = tb.get(TAG_BUNDLE_VERSION);
    printf("  firmware bundle 0x%08x (%u.%u.%u.%u)", b, b >> 24,
           (b >> 16) & 0xffu, (b >> 8) & 0xffu, b & 0xffu);
    if (tb.has(TAG_CM_FW_VERSION))
      printf("  cm fw 0x%08x", tb.get(TAG_CM_FW_VERSION));
    printf("\n");
  }
  if (act == Action::READ) return true;
  if (!fw_ok(tb, act)) return false;
  if (mode == MODE_FORCED) {
    printf("  REFUSED: the clock is FORCED (not by arcclk, which never"
           " forces); limits are off.  tt-smi -r restarts the ARC.\n");
    return false;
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
      return false;
    }
    if (target > before) {
      if (target - before > MAX_STEP_UP_MHZ) {
        printf("  REFUSED: %u -> %u is more than %u MHz up; step it\n",
               before, target, MAX_STEP_UP_MHZ);
        return false;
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
    if (!send(c, "AICLK_GO_BUSY", MSG_GO_BUSY, 0, 0)) return false;
  } else if (act == Action::BUSY) {
    if (!cool_enough(tb)) return false;
    if (!send(c, "AICLK_GO_BUSY", MSG_GO_BUSY, 0, 0)) return false;
  } else {
    // Idle first, then lift the cap: the clock only goes down.
    if (!send(c, "AICLK_GO_LONG_IDLE", MSG_GO_LONG_IDLE, 0, 0)) return false;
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
    if (after == target)
      printf("  OK: capped at %u MHz and busy, running %u MHz\n", target,
             after);
    else
      printf("  BELOW CAP: capped at %u MHz and busy, running %u MHz (a"
             " firmware limit holds it down, or it has not settled)\n",
             target, after);
  } else if (act == Action::BUSY) {
    if (fwmax != 0 && after == fwmax)
      printf("  OK: busy, running %u MHz (the firmware fmax)\n", after);
    else if (after > before)
      printf("  OK: busy, running %u MHz, under the firmware fmax %u (a"
             " limit holds it, or it has not settled)\n", after, fwmax);
    else
      printf("  NOT UP: busy, but still %u MHz\n", after);
  } else {
    printf("  released: idle, no host cap, running %u MHz\n", after);
  }
  return true;
}

void usage() {
  fprintf(stderr,
          "usage: arcclk (--dev N | --mock) [--queue Q] [--at MHZ | "
          "--busy | --release]\n"
          "  no action: read the clock, mode, VCORE, power and temperature.\n"
          "  --at MHZ: host fmax MHZ then GO_BUSY (%u..%u, at most +%u MHz\n"
          "    per step, up only under %.0f C); every firmware limit stays.\n"
          "    Needs firmware v19.8+ (18.8 has no host fmax).\n"
          "  --busy: GO_BUSY only: the clock goes to the firmware fmax\n"
          "    under every firmware limit (up only under %.0f C).\n"
          "  --release: GO_LONG_IDLE then host fmax off.\n"
          "  Never sends FORCE_AICLK.  Idle card only (no mfmxctl, no "
          "tt-smi).\n",
          OUR_MIN_MHZ, OUR_MAX_MHZ, MAX_STEP_UP_MHZ, MAX_TEMP_UP_C,
          MAX_TEMP_UP_C);
}

}  // namespace

int main(int argc, char** argv) {
  int dev = -1;
  unsigned q = 3;
  bool mock = false;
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
    } else {
      usage();
      return 2;
    }
  }
  if (nact > 1 || q >= NUM_QUEUES) {
    usage();
    return 2;
  }
  if (mock) {
    if (getenv("MOCK_NO_OPEN")) {   // as if the device would not open
      fprintf(stderr, "mock: open /dev/tenstorrent/N: Device or resource"
              " busy (MOCK_NO_OPEN)\n");
      return 1;
    }
    MockPort mp;
    printf("MOCK: all numbers below are FAKE\n");
    bool ok = run_card(mp, "mock card", q, act, target);
    printf("mock doorbells: %u\n", mp.doorbells);
    return ok ? 0 : 1;
  }
  if (dev < 0) {
    fprintf(stderr, "arcclk talks to a card: name one with --dev N\n");
    return 2;
  }
  HwPort hp;
  std::string err;
  if (!hp.open_dev("/dev/tenstorrent/" + std::to_string(dev), err)) {
    fprintf(stderr, "dev%d: %s\n", dev, err.c_str());
    return 1;
  }
  char label[32];
  snprintf(label, sizeof label, "card %d", dev);
  return run_card(hp, label, q, act, target) ? 0 : 1;
}
