// SPDX-License-Identifier: GPL-3.0-or-later
// ArcHost.h -- what the host ARC tools (arcpeek, arcmsg, arcclk) share:
// the tt-kmd ioctl ABI, a Port onto the Blackhole ARC tile (NoC0 (8,0))
// through 2 MiB TLB windows, the ARC host message queue protocol, the
// telemetry table walk, and MockArc, a fake ARC with the queue layout.
// Header only, no MFMx dependencies: each tool is one .cpp, built by
// srcs/host/arc/CMakeLists.txt with the MFMx module and installed beside
// it (mfmxctl's `clock` runs arcclk; machine_clock.py).
//
// Every tool here is for an IDLE card (no other opener sending ARC
// messages): the kernel driver and tt-smi use the same queues and there is
// no locking.  Queue 3 by default.
//
// QUEUES (tt-kmd blackhole.c, firmware msgqueue.c; ERISC_NOTES 9.18):
//   Scratch register 11 (0x80030400 + 4*11) holds the address of a 4-word
//   info block: [0] = base of the queues, [1] = slots | (queues << 8) =
//   4 | (4 << 8).  Each queue is 72 words (288 bytes):
//     words 0..7    header: 0 req_wptr, 1 resp_rptr (host writes);
//                           4 req_rptr, 5 resp_wptr (ARC writes), 6 serial
//     words 8..39   4 request slots of 8 words (word 0 low byte = command)
//     words 40..71  4 response slots of 8 words (word 0 low byte = status)
//   Pointers count 0..7 (twice the slot count): equal = empty, a difference
//   of 4 = full; the slot is pointer % 4.
//   Host: write the 8 request words, bump req_wptr, READ IT BACK (the
//   doorbell is in another TLB window: a read keeps the order), write 0 to
//   ARC_MSI_FIFO (0x800B0000), wait for resp_wptr != resp_rptr, read the
//   slot, bump resp_rptr.
// TELEMETRY (tt-system-firmware docs, tt-kmd telemetry.h; ERISC_NOTES
// 9.17): scratch 12 = data base, 13 = table header.  Table: word 0 version
// (major = bits 23:16), word 1 entry count, then entries from +8: low 16
// bits tag id, high 16 bits offset in words from the data base.
#ifndef ARCHOST_H
#define ARCHOST_H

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

namespace arc {

// ---- tt-kmd ioctl ABI (as MFMx srcs/host/include/TTKMDStuff.h) ----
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

// ---- the ARC tile ----
constexpr unsigned ARC_X = 8;
constexpr unsigned ARC_Y = 0;
constexpr uint32_t RESET_SCRATCH_BASE = 0x80030400u;
inline uint32_t scratch(unsigned n) { return RESET_SCRATCH_BASE + 4u * n; }
constexpr unsigned SC_BOOT_STATUS = 2;
constexpr unsigned SC_ERROR_STATUS0 = 4;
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
constexpr uint32_t EC_UNKNOWN_MSG = 0xff;   //< msgqueue.c MSG_ERROR_REPLY

// Telemetry tags (tt-kmd telemetry.h, decimal).
constexpr unsigned TAG_VCORE = 6;
constexpr unsigned TAG_POWER = 7;
constexpr unsigned TAG_ASIC_TEMP = 11;
constexpr unsigned TAG_AICLK = 14;
constexpr unsigned TAG_BUNDLE_VERSION = 28;   //< FLASH_BUNDLE_VERSION
constexpr unsigned TAG_CM_FW_VERSION = 29;    //< the ARC firmware itself
constexpr unsigned TAG_HEARTBEAT = 32;        //< TIMER_HEARTBEAT
constexpr unsigned TAG_AICLK_LIMIT_MAX = 63;

inline bool plausible_ptr(uint32_t p) {
  return p != 0 && p != 0xFFFFFFFFu && (p & 3u) == 0;
}

// ---- a port reads and writes u32 words of the ARC tile ----
struct Port {
  virtual ~Port() {}
  virtual bool rd32(uint32_t addr, uint32_t& v) = 0;
  virtual bool wr32(uint32_t addr, uint32_t v) = 0;
};

// The card: one 2 MiB TLB window per 2 MiB of ARC space touched (at most
// 4).  A read-only port (arcpeek) refuses every write.
struct HwPort : Port {
  struct Win {
    uint64_t base;
    uint32_t id;
    volatile uint8_t* p;
  };
  explicit HwPort(bool writable_) : writable(writable_) {}
  HwPort(const HwPort&) = delete;
  HwPort& operator=(const HwPort&) = delete;
  const bool writable;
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
      tt_free_tlb ft;
      memset(&ft, 0, sizeof ft);
      ft.in.id = at.out.id;
      (void)ioctl(fd, TT_IOCTL_FREE_TLB, &ft);
      return nullptr;
    }
    wins.push_back({base, at.out.id, (volatile uint8_t*)p});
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
      wins.back().base = ~0ull;   // never matched; freed by the destructor
      return nullptr;
    }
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
    if (!writable) {
      fprintf(stderr, "  write 0x%08x refused: read-only port\n", a);
      return false;
    }
    volatile uint32_t* p = map(a, lasterr);
    if (!p) {
      fprintf(stderr, "  write 0x%08x failed: %s\n", a, lasterr.c_str());
      return false;
    }
    *p = v;
    return true;
  }
};

// ---- the message queues ----
// Check that the ARC is ready for messages and find the queues; qbase is
// the base of queue 0.  verbose: print what was read (arcmsg).
inline bool find_queues(Port& port, uint32_t& qbase, bool verbose) {
  uint32_t boot = 0, info = 0;
  if (!port.rd32(scratch(SC_BOOT_STATUS), boot) ||
      !port.rd32(scratch(SC_MSG_QCB_PTR), info))
    return false;
  if (verbose)
    printf("  ARC_BOOT_STATUS 0x%08x  ready_for_msg=%u\n", boot, boot & 1u);
  if (boot == 0xFFFFFFFFu || !(boot & 1u)) {
    printf("  ARC_BOOT_STATUS 0x%08x: not ready for messages; stop\n", boot);
    return false;
  }
  if (!plausible_ptr(info)) {
    printf("  queue info pointer 0x%08x looks invalid; stop\n", info);
    return false;
  }
  uint32_t geom = 0;
  if (!port.rd32(info, qbase) || !port.rd32(info + 4, geom)) return false;
  if (verbose)
    printf("  queue info at 0x%08x: base 0x%08x geometry 0x%08x\n", info,
           qbase, geom);
  if (!plausible_ptr(qbase) || geom != (QUEUE_SLOTS | (NUM_QUEUES << 8))) {
    printf("  geometry 0x%08x is not 4 queues of 4 slots; stop\n", geom);
    return false;
  }
  return true;
}

// Send one request (word 0 low byte = command, words 1 and 2 = w1, w2) on
// queue q and collect the response.  Refuses to touch a queue that is not
// empty.  false: nothing sent, or sent without a clean answer (the caller
// cannot tell which; "no response" and the steps after the doorbell are
// the second kind).
inline bool transact(Port& port, uint32_t qbase, unsigned q, uint32_t cmd,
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

// ---- telemetry ----
struct TelEnt {
  unsigned id, off;
  uint32_t val;
};

// Walk the telemetry table: every entry with its value.  false (with why)
// if the pointers, version or count look wrong.
inline bool walk_telemetry(Port& port, uint32_t& tdata, uint32_t& tptr,
                           uint32_t& ver, std::vector<TelEnt>& ents,
                           std::string& why) {
  ents.clear();
  if (!port.rd32(scratch(SC_TELEMETRY_DATA), tdata) ||
      !port.rd32(scratch(SC_TELEMETRY_PTR), tptr)) {
    why = "telemetry pointers not readable";
    return false;
  }
  if (!plausible_ptr(tdata) || !plausible_ptr(tptr)) {
    why = "telemetry pointers look invalid";
    return false;
  }
  uint32_t count = 0;
  if (!port.rd32(tptr, ver) || !port.rd32(tptr + 4, count)) {
    why = "telemetry table not readable";
    return false;
  }
  const unsigned major = (ver >> 16) & 0xff;
  if (major > 1) {
    char b[96];
    snprintf(b, sizeof b, "telemetry major version %u is newer than these "
             "tools understand (1)", major);
    why = b;
    return false;
  }
  if (count == 0 || count > 256) {
    why = "implausible telemetry entry count " + std::to_string(count);
    return false;
  }
  for (uint32_t i = 0; i < count; ++i) {
    uint32_t e = 0, v = 0;
    if (!port.rd32(tptr + 8 + 4 * i, e)) {
      why = "telemetry entry not readable";
      return false;
    }
    const unsigned id = e & 0xffffu, off = e >> 16;
    if (!port.rd32(tdata + 4u * off, v)) {
      why = "telemetry value not readable";
      return false;
    }
    ents.push_back({id, off, v});
  }
  return true;
}

// The telemetry values by tag (ok = the table was walked).
struct Tel {
  bool ok = false;
  std::map<unsigned, uint32_t> v;
  uint32_t get(unsigned id) const {
    auto it = v.find(id);
    return it == v.end() ? 0u : it->second;
  }
  bool has(unsigned id) const { return v.count(id) != 0; }
  double temp_c() const {   // ASIC_TEMP is signed 16.16 degrees C
    return (double)(int32_t)get(TAG_ASIC_TEMP) / 65536.0;
  }
};

inline Tel read_tel(Port& port) {
  Tel t;
  uint32_t tdata = 0, tptr = 0, ver = 0;
  std::vector<TelEnt> ents;
  std::string why;
  if (!walk_telemetry(port, tdata, tptr, ver, ents, why)) return t;
  for (const TelEnt& e : ents) t.v[e.id] = e.val;
  t.ok = true;
  return t;
}

inline const char* mode_name(uint32_t m) {   // GET_AICLK data[2]
  static const char* const MODE[] = {"?", "uncontrolled", "PPM forced",
                                     "PPM unforced"};
  return m < 4 ? MODE[m] : "?";
}

// ---- MockArc: a fake ARC with the queue layout.  Each request goes to
// handle() (cmd = word 0 low byte; fill rs[1..], return the status); a
// telemetry table can be laid out with set_telemetry and kept live by
// tel().  All numbers FAKE.
struct MockArc : Port {
  static constexpr uint32_t QCB = 0x10017a00u;
  static constexpr uint32_t QBASE = 0x10017b00u;
  static constexpr uint32_t TTABLE = 0x10030000u;
  static constexpr uint32_t TDATA = 0x10031000u;
  std::map<uint32_t, uint32_t> m;
  std::vector<unsigned> tel_ids;   // tags in the table, in order
  unsigned doorbells = 0;
  MockArc() {
    m[scratch(SC_BOOT_STATUS)] = 0x5;     // ready_for_msg, hw_init 2
    m[scratch(SC_MSG_QCB_PTR)] = QCB;
    m[QCB] = QBASE;
    m[QCB + 4] = QUEUE_SLOTS | (NUM_QUEUES << 8);
  }
  // a table of these tags (version 0x100), values from tel()
  void set_telemetry(const std::vector<unsigned>& ids) {
    tel_ids = ids;
    m[scratch(SC_TELEMETRY_PTR)] = TTABLE;
    m[scratch(SC_TELEMETRY_DATA)] = TDATA;
    m[TTABLE] = 0x100;
    m[TTABLE + 4] = (uint32_t)ids.size();
    for (unsigned i = 0; i < ids.size(); ++i)
      m[TTABLE + 8 + 4 * i] = ids[i] | ((i + 3) << 16);
  }
  virtual uint32_t handle(uint32_t cmd, const uint32_t* rq, uint32_t* rs) = 0;
  virtual uint32_t tel(unsigned) { return 0; }
  uint32_t get(uint32_t a) {
    for (unsigned i = 0; i < tel_ids.size(); ++i)
      if (a == TDATA + 4 * (i + 3)) return tel(tel_ids[i]);
    auto it = m.find(a);
    return it == m.end() ? 0u : it->second;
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

}  // namespace arc

#endif  // ARCHOST_H
