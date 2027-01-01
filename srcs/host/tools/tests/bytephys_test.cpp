// SPDX-License-Identifier: GPL-3.0-or-later
// bytephys_test.cpp -- native test of the bytecode physics:
// xulam/vm.h (the machine, from XULAM, the sibling checkout),
// BytePrograms.h (BFB1 and BFB4, compiled from physics/phys/bfb/*.xulam
// by XULAM's xulam) against NativeFB.h (the EWP's native FB1/FB4, the
// very same code Physics.cpp runs).
// Build/run: see the bytephys_test line of run_native_tests.sh.
//
// Checks:
//   * bytecode FB1/FB4 leave EXACTLY the window native FB1/FB4 leave, for
//     many random windows and counter states, under several random
//     streams (uniform, always-low, always-high), drawing the same
//     numbers in the same order
//     (counters kept clear of 2^32, where native wraps and bytecode
//     saturates; saturation is checked on its own)
//   * every machine fault is caught: stack under/overflow, call
//     under/overflow (runaway recursion), bad opcode, jump past the end,
//     running off the end, bad site, bad/read-only field, fuel, bad
//     member id, member of the wrong element type
//   * frames: recursion through call/ret with locals (each frame's
//     locals survive its callees), storel/loadl, enter's argument move,
//     and the frame faults
//   * the test phys (physics/phys/tests): what the machinery needs
//     beyond bfb, dreg and mix -- the checked cast's faults, getColor
//     run for the host and HostColors, a function longer than a chunk
//     (the code cache).  The language itself is XULAM's to test (its
//     corpus and tests/xulam; slice g, 2026-12-17)
//   * the microbenchmark programs (ByteBench.h): each commits without a
//     fault, leaves every site but the center and the center's idx
//     (mData0) alone, and runs base + a whole number of pattern copies
//   * declared members: getBits/setBits against a bit-by-bit model over
//     all 80 state bits, setm saturates to the declared width, add/sub
//     saturate
// and prints the bytecode instructions per event (mean, max).
#include <cstdio>
#include <cstring>
#include <algorithm>
#include <cstdlib>
#include <vector>

#include "BytePrograms.h"
#include "ByteTests.h"       // test-only physics, physics/phys/tests
#include "ByteBench.h"       // microbenchmark, physics/bcpasm/benchgen.py
#include "ByteDReg.h"        // DReg + Res, physics/phys/dreg
#include "ByteMix.h"         // Mixer, physics/phys/mix (references)
#include "NativeFB.h"
#include "ByteCache.h"         // fast-RAM program cache (EWP)
#include "ByteColor.h"         // getColor on the host
#include "HostColors.h"        // ... with its shared table
#include <random>
#include <string>
#include <utility>

using namespace MFM;

namespace {

int g_bad = 0;

/* The generated BCP blobs, opened once (as the EWP does in initB). */
xulam::vm::BCPView openOrDie(const u8 * b, u32 n, const char * what) {
  xulam::vm::BCPView v{};
  if (const u32 bad = xulam::vm::openBCP(b, n, v)) {
    printf("FAIL: %s does not open (%u)\n", what, bad);
    exit(1);
  }
  return v;
}
const xulam::vm::BCPView g_phys =
  openOrDie(xulam::vm::BP_BCP, sizeof(xulam::vm::BP_BCP), "BP_BCP");
const xulam::vm::BCPView g_tests =
  openOrDie(xulam::vm::Tests::BP_BCP, sizeof(xulam::vm::Tests::BP_BCP),
            "Tests::BP_BCP");
const xulam::vm::BCPView g_bench =
  openOrDie(xulam::vm::Bench::BP_BCP, sizeof(xulam::vm::Bench::BP_BCP),
            "Bench::BP_BCP");
const xulam::vm::BCPView g_dreg =
  openOrDie(xulam::vm::DReg::BP_BCP, sizeof(xulam::vm::DReg::BP_BCP),
            "DReg::BP_BCP");
const xulam::vm::BCPView g_mix =
  openOrDie(xulam::vm::Mix::BP_BCP, sizeof(xulam::vm::Mix::BP_BCP),
            "Mix::BP_BCP");
const xulam::vm::Program PROG_BFB1 = {&g_phys, xulam::vm::BP_FUNC_BFB1};
const xulam::vm::Program PROG_BFB4 = {&g_phys, xulam::vm::BP_FUNC_BFB4};
xulam::vm::Program testProg(u16 f) { return {&g_tests, f}; }
xulam::vm::Program benchProg(u16 f) { return {&g_bench, f}; }

void check(bool ok, const char * what) {
  if (!ok) {
    if (g_bad < 20) printf("FAIL: %s\n", what);
    ++g_bad;
  }
}

struct Fault {
  u32 code;
};

/* The engine interface (xulam/vm.h, VM 2 slice a): random32 words from
   a deterministic stream, mode 0 xorshift, 1 all zeros (every draw the
   lowest value: oneIn always true), 2 a second xorshift stream (the
   complement's; until 2026-12-18 mode 2 drew the HIGHEST value, which
   no word stream can give through the VM's rejection draws).  The VM
   draws between and oneIn itself; native code (NativeFB.h, nativeDReg
   below) draws through this Env's between and oneIn, which use the
   VM's own arithmetic (Draws) over the same words, so native and
   bytecode consume the same words when they draw alike. */
struct Env {
  P4Atom mW[xulam::vm::SITES];
  u32 mState;
  int mMode;
  u32 mWords;                           // random32 calls, to compare
  xulam::vm::Draws mNative;             // native code's draws
  u32 mEmits;
  int mSplats;

  Env(u32 seed, int mode)
    : mState(seed | 1u), mMode(mode), mWords(0), mNative{}, mEmits(0),
      mSplats(0) { }

  u32 random32() {
    ++mWords;
    if (mMode == 1) return 0u;
    mState ^= mState << 13;
    mState ^= mState >> 17;
    mState ^= mState << 5;
    return mMode == 2 ? ~mState : mState;
  }

  P4Atom & atom(u32 sn) { return mW[sn]; }
  bool live(u32 sn) {
    return mW[sn].getType() != P4Atom::INACCESSIBLE_TYPE;
  }
  void emit(u32, u32) { ++mEmits; }
  u32 between(u32 lo, u32 hi) { return mNative.between(lo, hi, *this); }
  bool oneIn(u32 n) { return mNative.oneIn(n, *this); }
  void splat() { ++mSplats; }
  [[noreturn]] void fault(u32 f) { throw Fault{f}; }
};

bool sameWindow(const Env & a, const Env & b) {
  return memcmp(a.mW, b.mW, sizeof(a.mW)) == 0;
}

/* Native run n and bytecode run b drew alike: the same number of words
   and the same bits left over (b's are in the Machine's Draws, which
   the caller reset before the run). */
bool sameDraws(const Env & n, const Env & b, const xulam::vm::Machine & vm) {
  return n.mWords == b.mWords &&
         n.mNative.mBuffer == vm.mDraws.mBuffer &&
         n.mNative.mHave == vm.mDraws.mHave;
}

/* centerType: the bytecode programs only accept their own element type
   at the center (getm faults otherwise); native does not look. */
void fillWindow(Env & e, u32 seed, u16 centerType = 4u) {
  u32 s = seed * 2654435761u + 1u;
  for (u32 i = 0; i < xulam::vm::SITES; ++i) {
    s ^= s << 13;
    s ^= s >> 17;
    s ^= s << 5;
    e.mW[i] = P4Atom::makeAtom((u16) (s % 3u == 0u ? 0u : 4u));
    e.mW[i].mData0 = (u16) s;
    e.mW[i].mStg[0] = s % 7u;
    e.mW[i].mStg[1] = s >> 3;
  }
  // center counters that reach every FB1 branch
  const u32 stg0s[] = {0u, 1u, 2u, 3u, 500u};
  const u32 stg1s[] = {0u, 19u, 20u, 21u, 0x7ffffffeu, 0x7fffffffu};
  e.mW[0] = P4Atom::makeAtom(centerType);
  e.mW[0].mStg[0] = stg0s[seed % 5u];
  e.mW[0].mStg[1] = stg1s[(seed / 5u) % 6u];
}

void testEquivalence() {
  xulam::vm::Machine vm{};
  u64 insns[2] = {0, 0};
  u32 maxInsns[2] = {0, 0};
  long runs[2] = {0, 0};
  for (int mode = 0; mode < 3; ++mode) {
    for (u32 seed = 1; seed <= 3000; ++seed) {
      for (int fb = 0; fb < 2; ++fb) {
        Env n(seed * 7919u + (u32) mode, mode);
        Env b(seed * 7919u + (u32) mode, mode);
        const u16 ct = fb == 0 ? xulam::vm::BP_TYPE_BFB1
                               : xulam::vm::BP_TYPE_BFB4;
        fillWindow(n, seed, ct);
        fillWindow(b, seed, ct);
        const bool rn = fb == 0 ? nativeFB1(n) : nativeFB4(n);
        bool rb = false;
        vm.mDraws = xulam::vm::Draws{};
        try {
          rb = vm.run(fb == 0 ? PROG_BFB1
                              : PROG_BFB4, b, 10'000u);
        } catch (const Fault & f) {
          check(false, "bytecode FB faulted");
          continue;
        }
        check(rn == rb, "native and bytecode results differ");
        check(sameWindow(n, b), fb == 0 ? "FB1 windows differ"
                                        : "FB4 windows differ");
        check(sameDraws(n, b, vm), "random draws differ (words or bits)");
        insns[fb] += vm.mExecuted;
        maxInsns[fb] = vm.mExecuted > maxInsns[fb] ? vm.mExecuted
                                                   : maxInsns[fb];
        ++runs[fb];
      }
    }
  }
  printf("equivalence: %ld FB1 + %ld FB4 windows identical to native; "
         "bytecode instructions per event FB1 mean %.1f max %u, FB4 mean "
         "%.1f max %u\n", runs[0], runs[1],
         (double) insns[0] / (double) runs[0], maxInsns[0],
         (double) insns[1] / (double) runs[1], maxInsns[1]);
  const xulam::vm::BCPView & img = g_phys;
  printf("image: %u bytes, %u chunks, %u functions; machine %zu bytes\n",
         4u * (unsigned) img.mChunkStart[img.mChunkCount],
         (unsigned) img.mChunkCount, (unsigned) img.mFuncCount,
         sizeof(xulam::vm::Machine));
}

/* Pack a BCP blob as bcpasm.py's pack_bcp does (xulam/vm.h 'BCP'), from
   chunks back to back (each filled to whole words), fchunks[f] = function f's first chunk, a layout
   (or none) and a type table (first type, entry functions). */
std::vector<u32> packBCP(const std::vector<std::vector<u8>> & chunks,
                         const std::vector<u16> & fchunks,
                         const xulam::vm::Layout * lay,
                         u16 firstType = 0u,
                         const std::vector<u16> & tfunc = {},
                         const std::vector<u32> & syms = {},
                         const std::vector<u16> & cfunc = {},
                         const std::vector<u32> & image = {},
                         const std::vector<u8> & classes = {}) {
  using namespace xulam::vm;
  std::vector<u8> body;
  std::vector<u32> offs;
  auto pad = [&]() { while (body.size() % 4u) body.push_back(0u); };
  auto put16 = [&](u32 v) {
    body.push_back((u8) v);
    body.push_back((u8) (v >> 8));
  };
  std::vector<u16> starts;
  offs.push_back(BCP_HEADER_BYTES + (u32) body.size());
  u32 at = 0u;
  for (const auto & c : chunks) {
    starts.push_back((u16) (at / 4u));
    body.insert(body.end(), c.begin(), c.end());
    pad();                              // (OP_HALT0 is 0)
    at += ((u32) c.size() + 3u) & ~3u;
  }
  starts.push_back((u16) (at / 4u));
  offs.push_back(BCP_HEADER_BYTES + (u32) body.size());
  for (u16 v : starts) put16(v);
  pad();
  offs.push_back(BCP_HEADER_BYTES + (u32) body.size());
  for (u16 v : fchunks) put16(v);
  pad();
  const u32 nrefs = lay ? lay->mRefCount : 0u;
  u32 nats = 0u;
  offs.push_back(BCP_HEADER_BYTES + (u32) body.size());
  for (u32 r = 0; r < nrefs; ++r) {
    put16(lay->mRefs[r].mFirst);
    put16(lay->mRefs[r].mCount);
    nats = std::max(nats, (u32) lay->mRefs[r].mFirst + lay->mRefs[r].mCount);
  }
  offs.push_back(BCP_HEADER_BYTES + (u32) body.size());
  for (u32 a = 0; a < nats; ++a) {
    put16(lay->mAts[a].mType);
    body.push_back(lay->mAts[a].mPos);
    body.push_back(lay->mAts[a].mLen);
  }
  offs.push_back(BCP_HEADER_BYTES + (u32) body.size());
  for (u16 f : tfunc) put16(f);
  pad();
  offs.push_back(BCP_HEADER_BYTES + (u32) body.size());
  for (size_t t = 0; t < tfunc.size(); ++t) {
    const u32 s = t < syms.size() ? syms[t] : (u32) NO_SYMBOL;
    put16(s & 0xffffu);
    put16(s >> 16);
  }
  offs.push_back(BCP_HEADER_BYTES + (u32) body.size());   // v3 colors
  for (size_t t = 0; t < tfunc.size(); ++t)
    put16(t < cfunc.size() ? cfunc[t] : (u16) NO_FUNC);
  pad();
  u32 oimage = 0u;                      // v7: the IMAGE, a count then bytes
  if (!image.empty()) {
    oimage = BCP_HEADER_BYTES + (u32) body.size();
    const u32 n = (u32) image.size() * 4u;
    put16(n & 0xffffu);
    put16(n >> 16);
    for (u32 v : image) {
      put16(v & 0xffffu);
      put16(v >> 16);
    }
  }
  u32 oclasses = 0u;                    // v8: the CLASSES table, as is
  if (!classes.empty()) {
    oclasses = BCP_HEADER_BYTES + (u32) body.size();
    body.insert(body.end(), classes.begin(), classes.end());
    pad();
  }
  const u32 size = BCP_HEADER_BYTES + (u32) body.size();
  std::vector<u8> b(BCP_HEADER_BYTES, 0u);
  auto w16 = [&](u32 i, u32 v) {
    b[i] = (u8) v;
    b[i + 1u] = (u8) (v >> 8);
  };
  auto w32 = [&](u32 i, u32 v) {
    w16(i, v & 0xffffu);
    w16(i + 2u, v >> 16);
  };
  w32(BCPH_MAGIC, BCP_MAGIC);
  w16(BCPH_VERSION, BCP_VERSION);
  w16(BCPH_OPCOUNT, OP_COUNT);
  w32(BCPH_SIZE, size);
  w16(BCPH_CHUNKS, (u32) chunks.size());
  w16(BCPH_FUNCS, (u32) fchunks.size());
  w16(BCPH_REFS, nrefs);
  w16(BCPH_ATS, nats);
  w16(BCPH_FIRST_TYPE, firstType);
  w16(BCPH_TYPES, (u32) tfunc.size());
  for (u32 k = 0; k < 8u; ++k) w32(BCPH_OFF_CODE + 4u * k, offs[k]);
  w32(BCPH_OFF_IMAGE, oimage);
  w32(BCPH_OFF_CLASSES, oclasses);
  b.insert(b.end(), body.begin(), body.end());
  w32(BCPH_CHECKSUM, bcpChecksum(b.data(), size));
  std::vector<u32> words(size / 4u);    // 4-aligned storage
  memcpy(words.data(), b.data(), size);
  return words;
}

/* The CLASSES table of a blob, as its bytes (xulam/vm.h 'CLASSES'):
   the compiler gives every phys class records since XULAM phase 5 a2
   (2026-12-19), so a repack carries them over unchanged. */
std::vector<u8> classesOf(const void * blob) {
  using namespace xulam::vm;
  const u8 * b = (const u8 *) blob;
  const u32 o = bcpRd32(b, BCPH_OFF_CLASSES);
  if (o == 0u) return {};
  const u32 n = bcpRd16(b, o);
  const u32 nb = bcpRd16(b, o + 2u);
  const u32 nv = bcpRd16(b, o + 4u);
  return std::vector<u8>(b + o, b + o + 8u + 12u * n + 8u * nb + 4u * nv);
}

/* A hand-made image, packed and opened; bad = what openBCP said (then
   the image must not run).  Not copyable (img points into blob). */
struct RawImage {
  std::vector<u32> blob;
  xulam::vm::BCPView img{};
  xulam::vm::Program prog;
  u32 bad;

  RawImage(const std::vector<std::vector<u8>> & chunks,
           const std::vector<u16> & fchunks, const xulam::vm::Layout * lay)
    : blob(packBCP(chunks, fchunks, lay)) {
    bad = xulam::vm::openBCP((const u8 *) blob.data(),
                            (u32) (blob.size() * 4u), img);
    prog = {&img, 0u};
  }

  RawImage(const std::vector<u8> & one, const xulam::vm::Layout * lay)
    : RawImage(std::vector<std::vector<u8>>{one}, std::vector<u16>{0u},
               lay) { }

  RawImage(const RawImage &) = delete;
};

/* A hand-made layout for the member tests: member 0 is 4 bits at state
   bit 3 of type 4, member 1 is 8 bits at 28 (straddles mStg[0]/mStg[1])
   of type 4 and 3 bits at 77 (top of mData0) of type 9. */
const xulam::vm::MemberRef T_REFS[2] = {{0u, 1u}, {1u, 2u}};
const xulam::vm::MemberAt T_ATS[3] = {{4u, 3u, 4u}, {4u, 28u, 8u},
                                     {9u, 77u, 3u}};
const xulam::vm::Layout T_LAYOUT = {T_REFS, 2u, T_ATS};

u32 faultOfImage(const RawImage & ri, u32 fuel = 10'000u,
                 u16 centerType = 4u) {
  xulam::vm::Machine vm{};
  const xulam::vm::Program & p = ri.prog;
  // what verify() rejects never runs (the EWP's images are verified at
  // compile time): report it as the fault it stands for
  if (ri.bad) return ri.bad;
  Env e(1u, 0);
  fillWindow(e, 1u, centerType);
  try {
    vm.run(p, e, fuel);
  } catch (const Fault & f) {
    return f.code;
  }
  return 0u;
}

u32 faultOf(const std::vector<u8> & code, u32 fuel = 10'000u,
            const xulam::vm::Layout * lay = &T_LAYOUT, u16 centerType = 4u) {
  RawImage ri(code, lay);
  return faultOfImage(ri, fuel, centerType);
}

void testFaults() {
  using namespace xulam::vm;
  const u8 P8 = OP_PUSH8;
  check(faultOf({OP_DROP, OP_HALT1}) == BF_STACK_UNDER, "stack underflow");
  std::vector<u8> over;
  for (u32 i = 0; i <= Machine::STACK_SIZE; ++i) {
    over.push_back(P8);
    over.push_back(1);
  }
  over.push_back(OP_HALT1);
  check(faultOf(over) == BF_STACK_OVER, "stack overflow");
  check(faultOf({OP_RET}) == BF_CALL_UNDER, "return with no call");
  // (a chunk is whole words: what is cut short here ends on one)
  check(faultOf({OP_CALL, 0, 0, OP_HALT1}) == BF_CALL_OVER,
        "runaway recursion");
  check(faultOf({OP_HALT0, OP_CALL, 0, 0}) == BF_PC,
        "call with nothing to return to");
  // VM 2 slice e: no CLASSES table here, so every class is unknown
  check(faultOf({P8, 0, P8, 0, OP_VCALL, 16, 0, 0, 2, OP_HALT1}) == BF_CLASS &&
        faultOf({P8, 0, P8, 0, OP_IS, 16, 0, OP_HALT1}) == BF_CLASS &&
        faultOf({P8, 0, P8, 0, OP_AS, 16, 0, OP_HALT1}) == BF_CLASS,
        "verify: vcall, is, as of a class with no record");
  check(faultOf({OP_JMP, 3, OP_PUSH8, 1, OP_HALT1}) == BF_PC,
        "jump into an immediate");
  check(faultOf({OP_HALT0, OP_HALT0, OP_JZ, 0}) == BF_PC,
        "jz as the last instruction");
  check(faultOf({}) == BF_PC, "empty program");
  check(faultOf({OP_HALT0, 0xee}) == BF_OPCODE,
        "bad opcode where control never goes");
  check(faultOf({0xee}) == BF_OPCODE, "bad opcode");
  check(faultOf({OP_JMP, 9}) == BF_PC, "jump past the end");
  check(faultOf({P8, 1, P8, 1}) == BF_PC, "running off the end");
  check(faultOf({OP_PUSH32, 1}) == BF_PC, "truncated immediate");
  check(faultOf({P8, 41, OP_EMPTY, OP_HALT1}) == BF_SITE, "site 41");
  check(faultOf({P8, 0, P8, 5, OP_SETF, F_TYPE, OP_HALT1}) == BF_FIELD,
        "type is read-only");
  check(faultOf({P8, 0, OP_GETF, 9, OP_HALT1}) == BF_FIELD, "bad field");
  check(faultOf({OP_JMP, 0}, 1000u) == BF_FUEL, "infinite loop");
  check(faultOf({P8, 3, P8, 4, OP_ADD, OP_HALT1}) == 0u, "a good program");
  check(faultOf({P8, 0, OP_GETM, 2, 0, OP_HALT1}) == BF_MEMBER,
        "member id past the layout");
  check(faultOf({P8, 0, OP_GETM, 0, 0, OP_HALT1}, 100u, nullptr)
        == BF_MEMBER, "getm with no layout");
  check(faultOf({P8, 0, OP_GETM, 0, 0, OP_HALT1}, 100u, &T_LAYOUT, 5u)
        == BF_TYPE, "member of another element type");
  check(faultOf({P8, 0, P8, 1, OP_SETM, 0, 0, OP_HALT1}, 100u, &T_LAYOUT,
                9u) == BF_TYPE, "setm on another element type");
  check(faultOf({P8, 41, OP_GETM, 0, 0, OP_HALT1}) == BF_SITE,
        "getm site 41");
  check(faultOf({OP_HALT0, OP_HALT0, OP_GETM, 0}) == BF_PC,
        "truncated member id");
  check(faultOf({P8, 0, OP_GETM, 0, 0, OP_HALT1}) == 0u, "a good getm");
  check(faultOf({OP_LOADL, 0, OP_HALT1}) == BF_LOCAL, "loadl, no frame");
  check(faultOf({OP_ENTER, 0, 2, P8, 1, OP_STOREL, 2, OP_HALT1})
        == BF_LOCAL, "storel past the frame");
  check(faultOf({OP_ENTER, 2, 1, OP_HALT1}) == BF_FRAME, "nargs > nlocals");
  check(faultOf({OP_ENTER, 0, (u8) (Machine::LOCALS_SIZE + 1u), OP_HALT1})
        == BF_FRAME, "frame bigger than all locals");
  check(faultOf({OP_ENTER, 1, 1, OP_HALT1}) == BF_STACK_UNDER,
        "enter with a missing argument");
  check(faultOf({OP_ENTER, 0, 8, OP_CALL, 0, 0, OP_HALT1}) == BF_FRAME,
        "recursion runs out of locals");
  check(faultOf({OP_HALT0, OP_HALT0, OP_ENTER, 1}) == BF_PC,
        "truncated enter");
  // fuel is compared only at backward jumps and calls: a long straight
  // run may overshoot, a loop may not
  check(faultOf({OP_PUSH8, 1, OP_DROP, OP_PUSH8, 1, OP_DROP, OP_HALT1}, 2u)
        == 0u, "straight-line code is not stopped by fuel");
  check(faultOf({OP_PUSH8, 0, OP_JZ, 0, OP_HALT1}, 50u) == BF_FUEL,
        "a jz loop runs out of fuel");
  // chunks: cross-chunk jumps, calls by function, chunk bounds
  {
    RawImage a({{OP_XJMP, 1, 0, 0}, {OP_HALT1}}, {0u}, nullptr);
    check(faultOfImage(a) == 0u, "xjmp to another chunk");
    RawImage b({{OP_XJMP, 2, 0, 0}, {OP_HALT1}}, {0u}, nullptr);
    check(faultOfImage(b) == BF_PC, "xjmp to no chunk");
    RawImage c({{OP_XJMP, 1, 0, 1}, {OP_PUSH8, 1, OP_HALT1}}, {0u}, nullptr);
    check(faultOfImage(c) == BF_PC, "xjmp into an immediate");
    RawImage d({{OP_XJMP, 1, 0, 0}, {OP_XJMP, 0, 0, 0}}, {0u}, nullptr);
    check(faultOfImage(d, 100u) == BF_FUEL, "a loop across chunks");
    RawImage e({{OP_PUSH8, 0, OP_XJZ, 1, 0, 0, OP_HALT0}, {OP_HALT1}}, {0u},
               nullptr);
    check(faultOfImage(e) == 0u, "xjz taken");
    RawImage f({{OP_CALL, 1, 0, OP_HALT1}, {OP_RET}}, {0u}, nullptr);
    check(faultOfImage(f) == BF_PC, "call to no function");
    RawImage g({{OP_CALL, 1, 0, OP_HALT1}, {OP_RET}}, {0u, 1u}, nullptr);
    check(faultOfImage(g) == 0u, "call another chunk's function and return");
    RawImage h({{OP_HALT1}}, {1u}, nullptr);
    check(faultOfImage(h) == BF_PC, "a function in no chunk");
    // jmp over 253 never-run dups to the halt in the chunk's last byte
    std::vector<u8> big(xulam::vm::CHUNK_MAX, OP_DUP);
    big[0] = OP_JMP;
    big[1] = (u8) (xulam::vm::CHUNK_MAX - 1u);
    big.back() = OP_HALT1;
    check(faultOf(big) == 0u, "a full chunk");
    big.push_back(OP_HALT1);
    check(faultOf(big) == BF_PC, "a chunk over CHUNK_MAX");
  }
  printf("faults: every machine fault caught (verify() or the run)\n");
}

/* A layout for the reference tests: member 0 is a whole type 4 (bind
   only, width 0), member 1 is 4 bits at state bit 3 of type 4, member
   2 is a whole quark at bit 8 of type 4 and at bit 40 of type 9. */
const xulam::vm::MemberRef R_REFS[3] = {{0u, 1u}, {1u, 1u}, {2u, 2u}};
const xulam::vm::MemberAt R_ATS[4] = {{4u, 0u, 0u}, {4u, 3u, 4u},
                                     {4u, 8u, 0u}, {9u, 40u, 0u}};
const xulam::vm::Layout R_LAYOUT = {R_REFS, 3u, R_ATS};

/* The window the reference tests run in: site 2 a type 4 with mStg[0]
   0xabcd, site 3 a type 9, site 5 empty. */
Env refEnv() {
  Env e(1u, 0);
  fillWindow(e, 1u, 4u);
  e.mW[2] = P4Atom::makeAtom(4u);
  e.mW[2].mStg[0] = 0xabcdu;
  e.mW[3] = P4Atom::makeAtom(9u);
  e.mW[5] = P4Atom::makeEmptyAtom();
  return e;
}

/* Run code over R_LAYOUT in e: its fault (or verify's answer), and the
   top of the stack at the halt in *top. */
u32 refRunImage(const RawImage & ri, Env & e, u32 * top = nullptr) {
  if (ri.bad) return ri.bad;
  xulam::vm::Machine vm{};
  try {
    vm.run(ri.prog, e, 1000u);
  } catch (const Fault & f) {
    return f.code;
  }
  if (top) *top = vm.mDepth ? vm.mStack[vm.mDepth - 1u] : 0xdeadu;
  return 0u;
}

u32 refRun(const std::vector<u8> & code, Env & e, u32 * top = nullptr) {
  RawImage ri(code, &R_LAYOUT);
  return refRunImage(ri, e, top);
}

u32 refFault(const std::vector<u8> & code) {
  Env e = refEnv();
  return refRun(code, e);
}

/* The four bytes of push32 v. */
std::vector<u8> push32(u32 v) {
  return {xulam::vm::OP_PUSH32, (u8) v, (u8) (v >> 8), (u8) (v >> 16),
          (u8) (v >> 24)};
}

std::vector<u8> cat(std::vector<u8> a, const std::vector<u8> & b) {
  a.insert(a.end(), b.begin(), b.end());
  return a;
}

void testRefs() {
  using namespace xulam::vm;
  const u8 P8 = OP_PUSH8;
  const u8 CHK = (u8) (BIND_CHECKED >> 8);
  {
    Env e = refEnv();
    u32 top = 0u;
    check(refRun({P8, 2, OP_BIND, 1, 0, OP_HALT1}, e, &top) == 0u &&
          top == makeRef(4u, 2u, 3u), "refs: bind a member");
    check(refRun({P8, 5, OP_BIND, 1, 0, OP_HALT1}, e, &top) == 0u &&
          top == (makeRef(0u, 5u, 0u) | REF_INVALID),
          "refs: bind on the wrong type gives an invalid ref");
    check(refRun({P8, 3, OP_BIND, 2, CHK, OP_HALT1}, e, &top) == 0u &&
          top == makeRef(9u, 3u, 40u), "refs: cast to a whole quark");
    check(refRun({P8, 2, OP_BIND, 0, 0, OP_GETR, 3, 4, OP_HALT1}, e, &top)
          == 0u && top == ((0xabcdu >> 3) & 15u), "refs: getr");
    check(refRun(cat(push32(makeRef(4u, 0u, 0u)),
                     {OP_GETR, 3, 4, OP_HALT1}), e, &top) == 0u &&
          top == ((e.mW[0].mStg[0] >> 3) & 15u),
          "refs: self's ref is makeRef(type, 0, 0)");
    check(refRun(cat(cat({P8, 2, OP_BIND, 0, 0}, push32(3u)),
                     {OP_ADD, OP_GETR, 0, 4, OP_HALT1}), e, &top) == 0u &&
          top == ((0xabcdu >> 3) & 15u), "refs: a sub-ref is push, add");
    check(refRun({P8, 2, OP_BIND, 1, 0, P8, 200, OP_SETR, 0, 4, OP_HALT1},
                 e) == 0u && getBits(e.mW[2], 3u, 4u) == 15u,
          "refs: setr saturates to w");
    check(refRun({P8, 2, OP_BIND, 1, 0, OP_DUP, OP_ADDR, 0, 4, 0x80,
                  OP_ADDR, 0, 4, 2, OP_HALT1}, e) == 0u &&
          getBits(e.mW[2], 3u, 4u) == 2u, "refs: addr -128 stops at 0");
    check(refRun({P8, 2, OP_BIND, 1, 0, OP_ADDR, 0, 4, 127, OP_HALT1}, e)
          == 0u && getBits(e.mW[2], 3u, 4u) == 15u,
          "refs: addr +127 stops at 2^w - 1");
    check((e.mW[2].mStg[0] & ~(15u << 3)) == (0xabcdu & ~(15u << 3)),
          "refs: only the field changed");
    e.mW[2].mStg[1] = 0xffffffffu;
    check(refRun({P8, 2, OP_BIND, 0, 0, OP_ADDR, 32, 32, 1, OP_HALT1}, e)
          == 0u && e.mW[2].mStg[1] == 0xffffffffu,
          "refs: addr on 32 bits saturates");
  }
  check(refFault({P8, 5, OP_BIND, 1, CHK, OP_HALT1}) == BF_TYPE,
        "refs: the checked cast faults on the wrong type");
  check(refFault({P8, 5, OP_BIND, 1, 0, OP_GETR, 0, 4, OP_HALT1}) == BF_TYPE,
        "refs: an invalid ref faults when used");
  check(refFault(cat(push32(makeRef(9u, 0u, 0u)),
                    {OP_GETR, 0, 4, OP_HALT1})) == BF_TYPE,
        "refs: a ref to another type faults");
  check(refFault({P8, 0, OP_GETR, 0, 4, OP_HALT1}) == BF_REF,
        "refs: a word without VALID (a zeroed local) is no ref");
  check(refFault({P8, 2, OP_BIND, 1, 0, P8, 2, OP_EMPTY, OP_GETR, 0, 4,
                  OP_HALT1}) == BF_TYPE,
        "refs: an access after the atom changed type faults");
  check(refFault(cat(push32(makeRef(4u, 41u, 0u)), {OP_GETR, 0, 4,
                                                    OP_HALT1})) == BF_SITE,
        "refs: a ref to site 41");
  check(refFault(cat(push32(makeRef(4u, 0u, 78u)), {OP_GETR, 0, 4,
                                                    OP_HALT1})) == BF_REF,
        "refs: bits past the 80");
  check(refFault({P8, 41, OP_BIND, 1, 0, OP_HALT1}) == BF_SITE,
        "refs: bind site 41");
  check(refFault({OP_SETR, 0, 4, OP_HALT1}) == BF_STACK_UNDER,
        "refs: setr needs two operands");
  // verify
  check(refFault({P8, 4, OP_GETR, 80, 1, OP_HALT1}) == BF_REF,
        "refs: verify: off over 79");
  check(refFault({P8, 4, OP_GETR, 0, 0, OP_HALT1}) == BF_REF,
        "refs: verify: w 0");
  check(refFault({P8, 4, OP_SETR, 0, 33, OP_HALT1}) == BF_REF,
        "refs: verify: w 33");
  check(refFault({P8, 4, OP_ADDR, 70, 16, 1, OP_HALT1}) == BF_REF,
        "refs: verify: off + w over 80");
  check(refFault({P8, 4, OP_BIND, 3, 0, OP_HALT1}) == BF_MEMBER,
        "refs: verify: bind of no member");
  check(refFault({P8, 4, OP_BIND, 3, CHK, OP_HALT1}) == BF_MEMBER,
        "refs: verify: cast of no member");
  check(refFault({P8, 0, OP_GETM, 0, 0, OP_HALT1}) == BF_MEMBER,
        "refs: verify: getm of a whole");
  check(refFault({OP_HALT0, OP_HALT0, OP_HALT0, P8, 4, OP_ADDR, 0, 4}) == BF_PC,
        "refs: verify: truncated addr");
  printf("refs: bind, cast, getr, setr, addr and their faults\n");
}

/* Refs to local slots (references slice 4, xulam/vm.h 'LOCAL REFS'):
   refl, getr/setr/addr through them, a callee writing its caller's
   local, and the faults. */
void testLocalRefs() {
  using namespace xulam::vm;
  const u8 P8 = OP_PUSH8;
  Env e = refEnv();
  u32 top = 0u;
  check(refRun({OP_ENTER, 0, 2, OP_REFL, 1, OP_HALT1}, e, &top) == 0u &&
        top == makeLocalRef(1u), "local refs: refl names the slot");
  check(refRun({OP_ENTER, 0, 1, P8, 0x5a, OP_STOREL, 0, OP_REFL, 0,
                OP_GETR, 4, 4, OP_HALT1}, e, &top) == 0u && top == 5u,
        "local refs: getr");
  check(refRun({OP_ENTER, 0, 1, P8, 0x81, OP_STOREL, 0, OP_REFL, 0,
                P8, 200, OP_SETR, 2, 3, OP_LOADL, 0, OP_HALT1}, e, &top)
        == 0u && top == 0x9du, "local refs: setr saturates, keeps the rest");
  check(refRun({OP_ENTER, 0, 1, P8, 6, OP_STOREL, 0, OP_REFL, 0,
                OP_ADDR, 0, 3, 5, OP_LOADL, 0, OP_HALT1}, e, &top) == 0u &&
        top == 7u, "local refs: addr stops at 2^w - 1");
  check(refRun({OP_ENTER, 0, 1, P8, 6, OP_STOREL, 0, OP_REFL, 0,
                OP_ADDR, 0, 3, 0x80, OP_LOADL, 0, OP_HALT1}, e, &top) == 0u &&
        top == 0u, "local refs: addr -128 stops at 0");
  check(refRun(cat(cat({OP_ENTER, 0, 1}, push32(0xffffffffu)),
                   {OP_STOREL, 0, OP_REFL, 0, OP_ADDR, 0, 32, 1, OP_LOADL, 0,
                    OP_HALT1}), e, &top) == 0u && top == 0xffffffffu,
        "local refs: addr on all 32 bits saturates");
  check(refRun(cat(cat({OP_ENTER, 0, 1, P8, 0xab, OP_STOREL, 0, OP_REFL, 0},
                       push32(4u)),
                   {OP_ADD, OP_GETR, 0, 4, OP_HALT1}), e, &top) == 0u &&
        top == 0xau, "local refs: a sub-ref is push, add");
  {
    // main: a local, its ref to function 1, which writes 9 into it
    RawImage ri({{OP_ENTER, 0, 1, OP_REFL, 0, OP_CALL, 1, 0, OP_LOADL, 0,
                  OP_HALT1},
                 {OP_ENTER, 1, 1, OP_LOADL, 0, P8, 9, OP_SETR, 0, 8, OP_RET}},
                {0u, 1u}, &R_LAYOUT);
    check(refRunImage(ri, e, &top) == 0u && top == 9u,
          "local refs: a callee writes its caller's local");
    // a callee's own local, used after it returned
    RawImage gone({{OP_CALL, 1, 0, OP_GETR, 0, 4, OP_HALT1},
                   {OP_ENTER, 0, 1, OP_REFL, 0, OP_RET}},
                  {0u, 1u}, &R_LAYOUT);
    check(refRunImage(gone, e) == BF_LOCAL,
          "local refs: a returned frame's slot faults");
  }
  check(refFault({OP_REFL, 0, OP_HALT1}) == BF_LOCAL,
        "local refs: refl with no frame");
  check(refFault({OP_ENTER, 0, 1, OP_REFL, 1, OP_HALT1}) == BF_LOCAL,
        "local refs: refl past the frame");
  check(refFault({OP_ENTER, 0, 1, OP_REFL, 0, OP_GETR, 30, 4, OP_HALT1})
        == BF_REF, "local refs: bits crossing out of the slot");
  check(refFault(cat(push32(makeRef(0u, 62u, 0u)), {OP_GETR, 0, 4,
                                                    OP_HALT1})) == BF_SITE,
        "local refs: site 62 is neither a site nor a local");
  check(refFault({OP_ENTER, 0, 1, OP_REFL,
                  (u8) Machine::LOCALS_SIZE, OP_HALT1}) == BF_LOCAL,
        "local refs: verify: refl past all the slots");
  check(refFault({OP_ENTER, 0, 1, OP_REFL}) == BF_PC,
        "local refs: verify: truncated refl");
  printf("local refs: refl, getr/setr/addr on a slot, and their faults\n");
}

/* The state bits one at a time: mStg[0] 0..31, mStg[1] 32..63, mData0
   64..79. */
bool stateBit(const P4Atom & a, u32 i) {
  if (i < 32u) return (a.mStg[0] >> i) & 1u;
  if (i < 64u) return (a.mStg[1] >> (i - 32u)) & 1u;
  return (a.mData0 >> (i - 64u)) & 1u;
}

void testBits() {
  using namespace xulam::vm;
  u32 s = 12345u;
  auto rnd = [&s]() {
    s ^= s << 13;
    s ^= s >> 17;
    s ^= s << 5;
    return s;
  };
  for (u32 pos = 0; pos < STATE_BITS; ++pos) {
    for (u32 len = 1; len <= MAX_MEMBER_BITS && pos + len <= STATE_BITS;
         ++len) {
      P4Atom a = P4Atom::makeAtom(4u);
      a.mStg[0] = rnd();
      a.mStg[1] = rnd();
      a.mData0 = (u16) rnd();
      const P4Atom before = a;
      u32 want = 0u;
      for (u32 i = 0; i < len; ++i)
        want |= (u32) stateBit(a, pos + i) << i;
      check(getBits(a, pos, len) == want, "getBits");
      const u32 v = rnd() & lenMask(len);
      setBits(a, pos, len, v);
      bool ok = a.mParityAndType == before.mParityAndType;
      for (u32 i = 0; i < STATE_BITS; ++i) {
        const bool b = i >= pos && i < pos + len ? (v >> (i - pos)) & 1u
                                                 : stateBit(before, i);
        ok = ok && stateBit(a, i) == b;
      }
      check(ok, "setBits changed the wrong bits");
    }
  }

  // setm saturates to the declared width; add and sub saturate
  xulam::vm::Machine vm{};
  auto run = [&vm](const std::vector<u8> & code, Env & e) {
    RawImage ri(code, &T_LAYOUT);
    vm.run(ri.prog, e, 1000u);
  };
  {
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom before = e.mW[0];
    run({OP_PUSH8, 0, OP_PUSH8, 200, OP_SETM, 0, 0, OP_HALT1}, e);
    check(getBits(e.mW[0], 3u, 4u) == 15u, "setm saturates (200 -> 15)");
    P4Atom x = e.mW[0];
    setBits(x, 3u, 4u, getBits(before, 3u, 4u));
    check(memcmp(&x, &before, sizeof x) == 0, "setm touched other bits");
    run({OP_PUSH8, 0, OP_PUSH8, 0xab, OP_SETM, 1, 0, OP_PUSH8, 0,
         OP_GETM, 1, 0, OP_HALT1}, e);
    check(vm.mStack[0] == 0xabu, "straddling member round trip");
  }
  {
    Env e(1u, 0);
    fillWindow(e, 1u);
    run({OP_PUSH32, 0xff, 0xff, 0xff, 0xff, OP_PUSH8, 5, OP_ADD,
         OP_PUSH8, 3, OP_PUSH8, 5, OP_SUB, OP_HALT1}, e);
    check(vm.mStack[0] == 0xffffffffu, "add saturates");
    check(vm.mStack[1] == 0u, "sub saturates");
  }
  // the programs: age at its limit stays there (native would wrap to 0)
  {
    Env e(1u, 0);
    fillWindow(e, 1u, BP_TYPE_BFB4);
    e.mW[0].mStg[1] = 0xffffffffu;
    vm.run(PROG_BFB4, e, 10'000u);
    bool all = true;
    for (u32 i = 0; i < SITES; ++i) all = all && e.mW[i].mStg[1] == ~0u;
    check(all, "FB4 age saturates");
  }
  {
    Env e(1u, 1);                       // oneIn always true: the splat path
    fillWindow(e, 1u, BP_TYPE_BFB1);
    e.mW[0].mStg[0] = 0u;
    e.mW[0].mStg[1] = 0xfffffffeu;
    vm.run(PROG_BFB1, e, 10'000u);
    check(e.mW[0].mStg[1] == 0xffffffffu, "FB1 age saturates");
    check(e.mW[0].mStg[0] == 5u, "FB1 fuse set on the splat path");
  }
  // frames: sum(n) = n + sum(n - 1), recursively, reading its own n
  // again AFTER the recursive call returns
  {
    const u8 SUM = 1u, REC = 10u;       // function 1; offset in its chunk
    RawImage ri({{OP_PUSH8, 5, OP_CALL, SUM, 0, OP_HALT1},          // main
                 {OP_ENTER, 1, 1, OP_LOADL, 0, OP_JNZ, REC,         // sum(n)
                  OP_PUSH8, 0, OP_RET,                              // n == 0
                  OP_LOADL, 0, OP_PUSH8, 1, OP_SUB, OP_CALL, SUM, 0,  // rec
                  OP_LOADL, 0, OP_ADD, OP_RET}},
                {0u, 1u}, nullptr);
    check(ri.bad == 0u, "the sum image verifies");
    Env e(1u, 0);
    fillWindow(e, 1u);
    check(vm.run(ri.prog, e, 1000u), "sum halts with halt1");
    check(vm.mStack[0] == 15u, "recursive sum(5) == 15");
  }
  {
    const std::vector<u8> code = {
      OP_PUSH8, 3, OP_PUSH8, 4,
      OP_ENTER, 2, 3,           // slot 0 = 3, slot 1 = 4, slot 2 = 0
      OP_PUSH8, 7, OP_STOREL, 2,
      OP_LOADL, 2, OP_LOADL, 1, OP_LOADL, 0, OP_HALT1,
    };
    Env e(1u, 0);
    fillWindow(e, 1u);
    RawImage ri(code, nullptr);
    vm.run(ri.prog, e, 1000u);
    check(vm.mStack[0] == 7u && vm.mStack[1] == 4u && vm.mStack[2] == 3u,
          "enter moves args in order; storel/loadl");
  }
  printf("frames: recursion with locals, args, storel/loadl\n");

  // the generated type -> program table the EWP dispatches through
  check(entryFor(g_phys, BP_TYPE_BFB1) == BP_FUNC_BFB1, "entryFor BFB1");
  check(entryFor(g_phys, BP_TYPE_BFB4) == BP_FUNC_BFB4, "entryFor BFB4");
  check(entryFor(g_phys, BP_FIRST_TYPE - 1u) == NO_FUNC,
        "entryFor native");
  check(entryFor(g_phys, BP_FIRST_TYPE + BP_TYPE_COUNT) == NO_FUNC,
        "entryFor past the table");
  check(entryFor(g_phys, 0xffffu) == NO_FUNC, "entryFor huge");
  check(entryFor(g_phys, 0u) == NO_FUNC, "entryFor 0");
  printf("members: getBits/setBits match a bit model at every pos/len; "
         "setm, add, sub, FB1/FB4 ages saturate\n");
}

}  // namespace

/* Run a test-only xulam program with its element at the center;
   return the center atom afterwards. */
P4Atom runTest(const xulam::vm::Program & p, u16 type, Env & e) {
  xulam::vm::Machine vm{};
  e.mW[0] = P4Atom::makeAtom(type);
  try {
    check(vm.run(p, e, 10'000u), "test program commits");
  } catch (const Fault & f) {
    printf("FAIL: test program faulted %u\n", f.code);
    ++g_bad;
  }
  return e.mW[0];
}

/* The test phys (physics/phys/tests, .xulam since slice g, 2026-12-17):
   what the machinery needs beyond bfb, dreg and mix.  The language
   itself is tested by XULAM (its corpus and tests/xulam). */
void testTestPhys() {
  using namespace xulam::vm;
  using namespace xulam::vm::Tests;
  {
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TLoops), BP_TYPE_TLoops, e);
    check(getBits(a, 0u, 16u) == 55u, "loops: 1 + ... + 10");
  }
  {
    // longer than a chunk (testCodeCache evicts in the middle of it)
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TLong), BP_TYPE_TLong, e);
    check(getBits(a, 0u, 16u) == 121u && getBits(a, 16u, 16u) == 2500u,
          "long: 40 steps of a += 3, b += a");
  }
  for (int has = 0; has < 2; ++has) {
    // the checked cast faults on the wrong type; so does an access
    // after the atom changed type (the VM checks at every access)
    Env e(1u, 0);
    fillWindow(e, 1u);
    e.mW[0] = P4Atom::makeAtom(BP_TYPE_TCastFail);
    e.mW[1] = P4Atom::makeAtom(has ? BP_TYPE_TRefs : BP_TYPE_TMethods);
    u32 f = 0u;
    xulam::vm::Machine vm{};
    try {
      vm.run(testProg(BP_FUNC_TCastFail), e, 10'000u);
    } catch (const ::Fault & x) {
      f = x.code;
    }
    check(f == BF_TYPE && getBits(e.mW[0], 0u, 4u) == (u32) has,
          has ? "casts: an access after the atom changed faults"
              : "casts: a cast to the wrong type faults");
  }
  {
    // getColor run for the host (runColor), and its absence
    Machine vm{};
    u32 argb = 0u;
    u32 why = 0u;
    P4Atom c = P4Atom::makeAtom(BP_TYPE_TColor);
    check(runColor(vm, g_tests, c, 0u, argb, &why) && argb == 0xff000000u,
          "getColor of a fresh atom");
    setBits(c, 0u, 24u, 0x204060u);
    check(runColor(vm, g_tests, c, 0u, argb, &why) && argb == 0xff204060u,
          "getColor(0): 0xff000000 + hue");
    check(runColor(vm, g_tests, c, 5u, argb, &why) && argb == 0xff150505u,
          "getColor(5): the fixed color");
    P4Atom l = P4Atom::makeAtom(BP_TYPE_TLoops);
    check(colorFor(g_tests, BP_TYPE_TLoops) == NO_FUNC &&
          !runColor(vm, g_tests, l, 0u, argb, &why) && why == 0u,
          "no getColor: runColor says no, no fault");
  }
  {
    // the host's HostColors: getColor through the shared table, the
    // counters, a new selector, the appendix color for a type without
    // getColor (2026-12-08)
    HostColors & hc = HostColors::get();
    std::vector<u32> words((sizeof(Tests::BP_BCP) + 3u) / 4u);
    memcpy(words.data(), Tests::BP_BCP, sizeof(Tests::BP_BCP));
    hc.setSelector(0u);
    hc.load(words, "type " + std::to_string(BP_TYPE_TLoops) +
            " name=TLoops color=0x123456\n");
    P4Atom g = P4Atom::makeAtom(BP_TYPE_TColor);
    setBits(g, 0u, 24u, 0x204060u);               // hue
    u32 argb = 0u;
    const bool c1 = hc.colorOf(g, argb);
    check(c1 && argb == 0xff204060u, "HostColors: getColor(0), a run");
    argb = 0u;
    const bool c2 = hc.colorOf(g, argb);
    check(c2 && argb == 0xff204060u, "HostColors: the same atom, a hit");
    hc.setSelector(5u);
    const bool c3 = hc.colorOf(g, argb);
    check(c3 && argb == 0xff150505u, "HostColors: a new selector, a run");
    // four more hues in g's set (the shared table, 4 ways): three fill
    // it, the fourth evicts one (a collision; the other runs were cold)
    u32 filled = 0u;
    bool colored = true;
    P4Atom k = g;
    for (u32 hue = 1u; hue < (1u << 24) && filled < 4u; ++hue) {
      setBits(k, 0u, 24u, hue);
      if (hue != 0x204060u &&
          HostColors::setOf(k) == HostColors::setOf(g)) {
        colored = hc.colorOf(k, argb) && colored;
        ++filled;
      }
    }
    check(filled == 4u && colored, "HostColors: five atoms in one set");
    hc.flushCounts();
    const HostColors::Stats s = hc.stats();
    check(s.mCalls == 7u && s.mHits == 1u && s.mRuns == 6u &&
          s.mCollisions == 1u && s.mRaced == 0u,
          "HostColors: 7 calls, 1 hit, 6 runs, 1 of them a collision");
    P4Atom l = P4Atom::makeAtom(BP_TYPE_TLoops);
    check(hc.colorOf(l, argb) && argb == 0xff123456u,
          "HostColors: the appendix color without getColor");
    P4Atom m = P4Atom::makeAtom(BP_TYPE_TMethods);
    check(!hc.colorOf(m, argb), "HostColors: no color at all");
    check(hc.describe().find("cache hits 14.3%, runs 6 (cold 5, "
                             "collision 1, raced 0)") != std::string::npos,
          "HostColors: describe() shows the hit rate and the misses");
    hc.clear();
    check(!hc.colorOf(g, argb), "HostColors: cleared, nothing");
  }
  printf("test phys: a loop, a function past a chunk, the checked cast's "
         "faults, getColor and HostColors\n");
}

/* The microbenchmark programs, as the EWP's runBench runs them: Bench
   atom at the center, fuel 10,000. */
void testBench() {
  using xulam::vm::Machine;
  namespace BB = xulam::vm::Bench;
  const u32 per = 50u * 8u;             // benchgen PASSES * COPIES
  static u32 arena[Machine::ARENA_BYTES / 4u];  // the frame allocs one
  u32 base = 0u;
  printf("bench insns:");
  for (u32 i = 0; i < BB::BP_PROG_COUNT; ++i) {
    Env e(7u + i, 0);
    fillWindow(e, i);
    e.mW[0] = P4Atom::makeAtom(BB::BP_TYPE_Bench);
    e.mW[0].mData0 = (u16) (1234u + i);
    const Env before = e;
    Machine vm{};
    vm.setArena(arena);
    try {
      check(vm.run(benchProg(BB::BP_PROG_FUNCS[i]), e, 10'000u), "bench commits");
    } catch (const Fault & f) {
      printf("\nFAIL: bench %s faulted %u\n", BB::BP_PROG_NAMES[i], f.code);
      ++g_bad;
      continue;
    }
    printf(" %s %u", BB::BP_PROG_NAMES[i] + 4, vm.mExecuted);
    check(memcmp(&e.mW[1], &before.mW[1],
                 sizeof(P4Atom) * (xulam::vm::SITES - 1u)) == 0,
          "bench leaves the neighbors alone");
    check(e.mW[0].getType() == BB::BP_TYPE_Bench &&
          e.mW[0].mData0 == before.mW[0].mData0,
          "bench keeps the center's type and idx");
    if (i == 0u) base = vm.mExecuted;
    else check(vm.mExecuted > base && (vm.mExecuted - base) % per == 0u,
               "bench runs base + whole pattern copies");
  }
  printf("\n");
}

/* ByteCache.h's ring of 64-byte units, on a made-up image whose chunks
   have lengths chosen here: packing, hints and scans (two chunks sharing
   a hint), FIFO eviction, no wrapping inside a chunk, rebinding, and
   refreshOne (which also repairs a corrupted copy).  Then a long random
   walk against a plain model of the same ring. */
void testPacking() {
  using xulam::vm::BCPView;
  using xulam::vm::CodeCache;
  // chunks of 1, 1, 2, 4, 1, 3, 4, 4, 2, 1 units
  const u32 len[] = {52, 64, 68, 256, 4, 192, 196, 252, 128, 8};
  constexpr u32 N = sizeof(len) / sizeof(len[0]);
  std::vector<u8> bytes;
  std::vector<u16> starts;
  for (u32 c = 0; c < N; ++c) {
    starts.push_back((u16) (bytes.size() / 4u));
    for (u32 i = 0; i < len[c]; ++i) bytes.push_back((u8) (c * 31u + i * 7u));
  }
  starts.push_back((u16) (bytes.size() / 4u));
  BCPView img = g_phys;
  img.mCode = bytes.data();
  img.mChunkStart = (decltype(img.mChunkStart)) starts.data();
  img.mChunkCount = N;
  auto good = [&](const u8 * p, u32 c) {
    return memcmp(p, bytes.data() + 4u * starts[c], len[c]) == 0;
  };

  typedef CodeCache<512> Small;         // 8 units
  Small k{};
  k.reset();
  k.refreshOne();
  check(k.mRefreshes == 0u, "refresh: nothing bound, nothing done");
  k.bind(img);
  k.refreshOne();
  check(k.mRefreshes == 0u, "refresh: nothing held, nothing done");
  const u8 * p0 = k.chunk(0);           // unit 0
  const u8 * p1 = k.chunk(1);           // unit 1
  const u8 * p2 = k.chunk(2);           // units 2, 3
  const u8 * p4 = k.chunk(4);           // unit 4
  check(p1 == p0 + 64 && p2 == p0 + 128 && p4 == p0 + 256,
        "pack: chunks lie one after another, in units of 64 bytes");
  check(good(p0, 0) && good(p1, 1) && good(p2, 2) && good(p4, 4),
        "pack: each holds its chunk's bytes");
  check(k.chunk(0) == p0 && k.chunk(1) == p1 && k.chunk(2) == p2 &&
        k.chunk(4) == p4 && k.mMisses == 4u && k.mScans == 0u,
        "hint: hits by hint, nothing counted");
  const u8 * p3 = k.chunk(3);           // 4 units, 3 left: units 0..3
  check(p3 == p0 && good(p3, 3) && k.chunk(4) == p4 && k.mMisses == 5u,
        "ring: a chunk does not wrap, and evicts only what it covers");
  const u8 * p0b = k.chunk(0);          // unit 4: chunk 4 goes
  check(p0b == p4 && good(p0b, 0) && k.mMisses == 6u && k.chunk(3) == p3 &&
        k.mMisses == 6u, "fifo: the next units in turn");
  k.chunk(4);
  check(k.mMisses == 7u, "fifo: the evicted one misses again");
  k.bind(img);
  check(k.chunk(3) == p3 && k.mMisses == 7u,
        "bind: the same image keeps the chunks");

  // refreshOne: the chunks held in turn (3, 0, 4), and repairs
  u8 * q = const_cast<u8 *>(k.chunk(0));
  q[3] ^= 0x40u;                        // a flipped bit
  k.refreshOne();
  check(k.mRefreshes == 1u && !good(q, 0), "refresh: chunk 3 first");
  k.refreshOne();
  check(k.mRefreshes == 2u && good(q, 0),
        "refresh: then chunk 0, its corrupted copy repaired");
  k.refreshOne();
  const_cast<u8 *>(p3)[255] ^= 1u;
  k.refreshOne();
  check(k.mRefreshes == 4u && good(p3, 3),
        "refresh: round to chunk 3 again, its last byte too");

  const BCPView other = img;
  k.bind(other);
  const u32 m = k.mMisses;
  check(good(k.chunk(3), 3) && k.mMisses == m + 1u,
        "bind: another image empties the cache");

  // two chunks sharing a hint entry: a 1-entry hint table
  CodeCache<512, 1> sh{};
  sh.reset();
  sh.bind(img);
  const u8 * s0 = sh.chunk(0);
  const u8 * s1 = sh.chunk(1);          // overwrites the hint
  check(sh.chunk(0) == s0 && sh.mScans == 1u && sh.mMisses == 2u,
        "hint: a shared entry falls back to a scan hit");
  check(sh.chunk(0) == s0 && sh.mScans == 1u,
        "hint: the scan rewrote the hint");
  check(sh.chunk(1) == s1 && sh.mScans == 2u, "hint: and back");

  // a random walk: the same hits and misses as a model that keeps
  // (chunk, first unit) pairs, and always the right bytes
  auto walk = [&](auto & cache, u32 units) {
    std::vector<std::pair<u32, u32>> held;
    std::mt19937 rng(units);
    u32 next = 0u;
    u32 misses = 0u;
    cache.reset();
    cache.bind(img);
    for (u32 step = 0; step < 50'000u; ++step) {
      const u32 c = rng() % N;
      bool hit = false;
      for (const auto & h : held) hit = hit || h.first == c;
      if (!hit) {
        ++misses;
        const u32 n = (len[c] + 63u) / 64u;
        const u32 u = next + n <= units ? next : 0u;
        std::vector<std::pair<u32, u32>> left;
        for (const auto & h : held) {
          const u32 e = h.second + (len[h.first] + 63u) / 64u;
          if (e <= u || h.second >= u + n) left.push_back(h);
        }
        held = left;
        held.push_back({c, u});
        next = (u + n) % units;
      }
      if (!good(cache.chunk(c), c) || cache.mMisses != misses) return false;
      if (step % 7u == 0u) cache.refreshOne();
    }
    return true;
  };
  CodeCache<256> w4{};
  CodeCache<512, 2> w8{};
  CodeCache<832, 4> w13{};
  CodeCache<3072> w48{};
  check(walk(w4, 4u) && walk(w8, 8u) && walk(w13, 13u) && walk(w48, 48u),
        "walk: the ring keeps, evicts and serves what the model does");
  check(w48.mMisses == N, "walk: all ten fit in 3 KB, one miss each");

  // every length a chunk can have: its bytes and no more
  {
    alignas(4) u8 from[256];
    for (u32 i = 0; i < 256u; ++i) from[i] = (u8) (i * 37u + 11u);
    bool all = true;
    for (u32 n = 4u; n <= 256u; n += 4u) {
      const u16 two[2] = {0u, (u16) (n / 4u)};
      BCPView v = g_phys;
      v.mCode = from;
      v.mChunkStart = (decltype(v.mChunkStart)) two;
      v.mChunkCount = 1u;
      CodeCache<512> c{};
      c.reset();
      memset(c.mCode, 0xee, sizeof(c.mCode));
      c.bind(v);
      const u8 * p = c.chunk(0);
      all = all && memcmp(p, from, n) == 0 && p[n] == 0xee;
    }
    check(all, "words: a chunk of whole words, and nothing past it");
  }
}

/* ByteCache.h: code run through the chunk cache behaves exactly as in
   place, for the physics (FB1 calls kabam: a second chunk) and for a
   function split across chunks (the test physics); testPacking checks
   where chunks go.  And the dispatch mask: an opcode byte
   past OP_COUNT faults BF_OPCODE (unverified code, as only corruption
   could make it). */
void testCodeCache() {
  using xulam::vm::Program;
  using xulam::vm::BCPView;
  using xulam::vm::CodeCache;
  using xulam::vm::BP_TYPE_BFB1;
  using xulam::vm::BP_TYPE_BFB4;
  using xulam::vm::OP_COUNT;
  using xulam::vm::OP_HALT1;
  using xulam::vm::BF_OPCODE;
  xulam::vm::Machine vm{};
  CodeCache<3072> cache{};
  cache.reset();
  const Program * progs[2] = {&PROG_BFB1, &PROG_BFB4};
  for (u32 seed = 1; seed <= 600; ++seed) {
    for (int mode = 0; mode < 3; ++mode) {
      const int fb = (int) (seed % 2u);
      const u16 ct = fb == 0 ? BP_TYPE_BFB1 : BP_TYPE_BFB4;
      Env a(seed, mode);
      Env b(seed, mode);
      fillWindow(a, seed, ct);
      fillWindow(b, seed, ct);
      bool ra = false;
      bool rb = false;
      xulam::vm::Draws da{};
      try {
        vm.mDraws = xulam::vm::Draws{};
        ra = vm.run(*progs[fb], a, 10'000u);
        da = vm.mDraws;
        vm.mDraws = xulam::vm::Draws{};
        rb = vm.run(*progs[fb], b, 10'000u, cache);
      } catch (const Fault &) {
        check(false, "cache: a program faulted");
        continue;
      }
      check(ra == rb && sameWindow(a, b) && a.mWords == b.mWords &&
            da.mBuffer == vm.mDraws.mBuffer && da.mHave == vm.mDraws.mHave,
            "cache: cached run differs from in place");
    }
  }
  const BCPView & img = g_phys;
  check(cache.mMisses <= img.mChunkCount && cache.mMisses >= 2u,
        "cache: each chunk misses once, then hits");
  // the test physics has a function longer than a chunk: run every
  // test program through the smallest cache (one big chunk or a few
  // small ones: evictions mid-call) and in place
  {
    namespace T = xulam::vm::Tests;
    CodeCache<xulam::vm::CHUNK_MAX> two{};
    two.reset();
    u32 split = 0u;
    for (u32 f = 0; f < g_tests.mFuncCount; ++f) {
      const u32 c = g_tests.mFuncChunk[f];
      if (c + 1u < g_tests.mChunkCount &&
          (f + 1u == g_tests.mFuncCount ||
           g_tests.mFuncChunk[f + 1u] > c + 1u)) ++split;
    }
    check(split > 0u, "cache: the test image has a split function");
    for (u32 i = 0; i < T::BP_PROG_COUNT; ++i) {
      for (u32 seed = 1; seed <= 20; ++seed) {
        Env a(seed, 0);
        Env b(seed, 0);
        fillWindow(a, seed, 4u);
        fillWindow(b, seed, 4u);
        u32 fa = 0u;
        u32 fbb = 0u;
        bool ra = false;
        bool rb = false;
        try { ra = vm.run(testProg(T::BP_PROG_FUNCS[i]), a, 10'000u); }
        catch (const Fault & f) { fa = f.code; }
        try { rb = vm.run(testProg(T::BP_PROG_FUNCS[i]), b, 10'000u, two); }
        catch (const Fault & f) { fbb = f.code; }
        check(fa == fbb && ra == rb && sameWindow(a, b),
              "cache: the smallest cache changes a test program's run");
      }
    }
    check(two.mMisses > 2u, "cache: the smallest cache evicted");
  }
  testPacking();
  // the dispatch mask: bytes at or past OP_COUNT cannot jump wild
  auto runRaw = [&](std::vector<u8> code) -> u32 {
    Env e(1u, 0);
    fillWindow(e, 1u, 4u);
    RawImage ri(code, nullptr);       // fails verifyBCP: run it anyway,
    xulam::vm::viewBCP((const u8 *) ri.blob.data(), ri.img);  // as only
    try {                               // corruption could
      vm.run(ri.prog, e, 100u);
    } catch (const Fault & f) {
      return f.code;
    }
    return 0u;
  };
  // dispatch masks the byte to OPS_SLOTS (64 since aed3cd1; 32 when
  // OP_COUNT was 32 = OPS_SLOTS): a masked byte at or past OP_COUNT
  // faults BF_OPCODE, a byte above the mask runs the slot it masks to
  constexpr u32 SLOTS = xulam::vm::Machine::OPS_SLOTS;
  static_assert(SLOTS < 256u, "the mask checks need a byte above it");
  const u8 above = (u8) (~(SLOTS - 1u) & 0xffu);  // the bits past the mask
  if (SLOTS > (u32) OP_COUNT) {
    check(runRaw({(u8) OP_COUNT}) == BF_OPCODE,
          "mask: the first slot past OP_COUNT faults BF_OPCODE");
    check(runRaw({(u8) (SLOTS - 1u)}) == BF_OPCODE,
          "mask: the last slot faults BF_OPCODE");
    check(runRaw({(u8) (above | OP_COUNT)}) == BF_OPCODE,
          "mask: a byte above the mask landing past OP_COUNT faults");
  }
  check(runRaw({(u8) (SLOTS | OP_HALT1)}) == 0u,
        "mask: a flip above the mask runs the masked opcode");
  check(runRaw({(u8) (above | xulam::vm::OP_HALT0)}) == 0u,
        "mask: the top bits set still run halt0");
  // EXT masks k to EXT_SLOTS the same way (Int slice 1): past X_COUNT
  // faults, a byte above the mask runs the op it masks to
  {
    using namespace xulam::vm;
    const u8 P8 = OP_PUSH8;
    check(runRaw({P8, 1, P8, 2, OP_EXT, (u8) X_COUNT, OP_HALT1}) ==
          BF_OPCODE, "ext mask: k past X_COUNT faults BF_OPCODE");
    check(runRaw({P8, 1, P8, 2, OP_EXT, (u8) (EXT_SLOTS - 1u), OP_HALT1})
          == BF_OPCODE, "ext mask: the last slot faults BF_OPCODE");
    const u8 aboveExt = (u8) ((0xffu & ~(EXT_SLOTS - 1u)) | X_SADD);
    check(runRaw({P8, 1, P8, 2, OP_EXT, aboveExt, OP_HALT1})
          == 0u, "ext mask: a byte above the mask runs the masked op");
  }
  printf("code cache: %u scans, %u misses, %u bytes copied; "
         "cache<3072> %zu bytes\n",
         (unsigned) cache.mScans, (unsigned) cache.mMisses,
         (unsigned) cache.mBytesCopied, sizeof(cache));
}

/* BCP blobs (xulam/vm.h 'BCP'): bcpasm.py and packBCP pack the same
   bytes; verifyBCP / openBCP refuse every kind of damage to the blob
   itself, and a flipped code byte under a fixed checksum still fails. */
void testBCP() {
  using namespace xulam::vm;
  // repack the physics from its opened view: identical to bcpasm's blob
  {
    std::vector<std::vector<u8>> chunks;
    for (u32 c = 0; c < g_phys.mChunkCount; ++c)
      chunks.emplace_back(chunkCode(g_phys, c), chunkCode(g_phys, c + 1u));
    std::vector<u16> fch(g_phys.mFuncChunk,
                         g_phys.mFuncChunk + g_phys.mFuncCount);
    std::vector<u16> tf(g_phys.mTypeFunc,
                        g_phys.mTypeFunc + g_phys.mTypeCount);
    std::vector<u32> sy(g_phys.mSymbols,
                        g_phys.mSymbols + g_phys.mTypeCount);
    // bfb's types have getColor since 2026-12-09 (Liv): repack it too
    std::vector<u16> cf(g_phys.mColorFunc,
                        g_phys.mColorFunc + g_phys.mTypeCount);
    const std::vector<u32> w = packBCP(chunks, fch, &g_phys.mLayout,
                                       g_phys.mFirstType, tf, sy, cf, {},
                                       classesOf(BP_BCP));
    check(w.size() * 4u == sizeof(BP_BCP) &&
          memcmp(w.data(), BP_BCP, sizeof(BP_BCP)) == 0,
          "bcp: packBCP == bcpasm.py's blob");
  }
  check(g_phys.mTypeCount == BP_TYPE_COUNT &&
        g_phys.mFirstType == BP_FIRST_TYPE, "bcp: the type table");
  // damage, one kind at a time, on a copy of the physics blob
  const u32 n = sizeof(BP_BCP);
  auto damaged = [&](u32 at, u8 x, bool fixSum) -> u32 {
    std::vector<u32> w(n / 4u);
    memcpy(w.data(), BP_BCP, n);
    u8 * b = (u8 *) w.data();
    b[at] ^= x;
    if (fixSum) {
      const u32 h = bcpChecksum(b, n);
      memcpy(b + BCPH_CHECKSUM, &h, 4u);  // (little-endian host)
    }
    BCPView v{};
    return openBCP(b, n, v);
  };
  check(damaged(BCPH_MAGIC, 1u, true) == BCP_BAD_MAGIC, "bcp: magic");
  check(damaged(BCPH_VERSION, 1u, true) == BCP_BAD_VERSION, "bcp: version");
  check(damaged(BCPH_OPCOUNT, 1u, true) == BCP_BAD_VERSION,
        "bcp: opcode count");
  // (+64 KB: past the room whatever the blob's size)
  check(damaged(BCPH_SIZE + 2u, 1u, true) == BCP_BAD_SIZE, "bcp: size field");
  check(damaged(BCP_HEADER_BYTES + 5u, 1u, false) == BCP_BAD_CHECKSUM,
        "bcp: a flipped code byte breaks the checksum");
  check(damaged(BCPH_OFF_FUNC_CHUNK, 0x02u, true) == BCP_BAD_TABLE,
        "bcp: a misaligned table");
  check(damaged(BCPH_OFF_ATS + 1u, 0x10u, true) == BCP_BAD_TABLE,
        "bcp: a table past the end");
  check(damaged(BCPH_OFF_IMAGE, 1u, true) == BCP_BAD_TABLE,
        "bcp: a misaligned IMAGE table");
  check(damaged(BCPH_OFF_IMAGE + 2u, 1u, true) == BCP_BAD_TABLE,
        "bcp: an IMAGE table past the end");
  {
    // (the bench's blob: compiled phys reach members by getr/setr since
    // references' slice 2, so bfb's Layout is empty; the bench's getm
    // patterns keep one)
    const u8 * bb = Bench::BP_BCP;
    const u32 bn = sizeof(Bench::BP_BCP);
    auto benchDamaged = [&](u32 at, u8 x) -> u32 {
      std::vector<u32> w(bn / 4u);
      memcpy(w.data(), bb, bn);
      u8 * b = (u8 *) w.data();
      b[at] ^= x;
      const u32 h = bcpChecksum(b, bn);
      memcpy(b + BCPH_CHECKSUM, &h, 4u);  // (little-endian host)
      BCPView v{};
      return openBCP(b, bn, v);
    };
    check(bcpRd16(bb, BCPH_ATS) > 0u, "bcp: the bench has a Layout");
    const u32 oats = bcpRd32(bb, BCPH_OFF_ATS);
    check(benchDamaged(oats + 3u, 0x40u) == BCP_BAD_LAYOUT,
          "bcp: a member over 32 bits");
    const u32 orefs = bcpRd32(bb, BCPH_OFF_REFS);
    check(benchDamaged(orefs + 2u, 0x08u) == BCP_BAD_LAYOUT,
          "bcp: a member ref past the ats");
    const u32 ot = bcpRd32(BP_BCP, BCPH_OFF_TYPE_FUNC);
    check(damaged(ot, 0x40u, true) == BCP_BAD_TYPES,
          "bcp: a type naming no function");
  }
  {
    // the first opcode byte made unknown, checksum fixed: the code check
    const u32 oc = bcpRd32(BP_BCP, BCPH_OFF_CODE);
    check(damaged(oc, 0xe0u, true) == BF_OPCODE,
          "bcp: verify still checks the code");
  }
  {
    BCPView v{};
    check(openBCP(BP_BCP, n - 4u, v) == BCP_BAD_SIZE &&
          v.mBase == nullptr, "bcp: room smaller than the blob");
    std::vector<u32> w(n / 4u + 1u);
    memcpy((u8 *) w.data() + 1, BP_BCP, n);
    check(openBCP((const u8 *) w.data() + 1, n, v) == BCP_BAD_SIZE,
          "bcp: a misaligned blob");
    check(verifyBCP(BP_BCP, n + 4u) == BCP_BAD_SIZE &&
          verifyBCP(BP_BCP, 60u) == BCP_BAD_SIZE, "bcp: sizes");
  }
  printf("bcp: physics blob %u bytes, packers agree, damage refused\n",
         (unsigned) n);
}

/* Atom symbols (xulam/vm.h 'SYMBOLS'): xulam's @symbol(..) reaches the
   blob's table; types without one have none; lookups both ways; bad or
   repeated slots are refused. */
void testSymbols() {
  using namespace xulam::vm;
  static_assert(symbolWord("DR") == DReg::BP_SYMBOL_DReg, "DR");
  static_assert(symbolWord("l_9") == Tests::BP_SYMBOL_TLoops, "l_9");
  static_assert(symbolWord("_l9") == 0x00396c5fu, "_l9: a leading _");
  static_assert(symbolWord("") == NO_SYMBOL &&
                symbolWord("ABCD") == NO_SYMBOL &&
                symbolWord("9a") == NO_SYMBOL &&
                symbolWord("a-") == NO_SYMBOL &&
                symbolWord("x") == (u32) 'x', "symbolWord rules");
  static_assert(symbolSlotOk(0u) && symbolSlotOk(symbolWord("Re")) &&
                !symbolSlotOk(0x00520044u) &&       // "D\0R": a hole
                !symbolSlotOk(0x44434241u) &&       // 4 chars
                !symbolSlotOk((u32) '9'), "symbolSlotOk");
  check(typeOfSymbol(g_dreg, symbolWord("DR")) == DReg::BP_TYPE_DReg &&
        typeOfSymbol(g_dreg, symbolWord("Re")) == DReg::BP_TYPE_Res &&
        typeOfSymbol(g_dreg, symbolWord("re")) == NO_TYPE &&
        typeOfSymbol(g_dreg, NO_SYMBOL) == NO_TYPE,
        "symbols: typeOfSymbol in dreg (case matters)");
  check(symbolOf(g_tests, Tests::BP_TYPE_TColor) == symbolWord("TC") &&
        symbolOf(g_tests, Tests::BP_TYPE_TLoops) == symbolWord("l_9") &&
        symbolOf(g_tests, Tests::BP_TYPE_TMethods) == NO_SYMBOL &&
        symbolOf(g_tests, 3u) == NO_SYMBOL &&
        symbolOf(g_phys, BP_TYPE_BFB1) == symbolWord("BF1"),
        "symbols: symbolOf, and unsymboled types");
  // repack dreg with its symbols: identical to bcpasm's blob
  {
    const BCPView & d = g_dreg;
    std::vector<std::vector<u8>> chunks;
    for (u32 c = 0; c < d.mChunkCount; ++c)
      chunks.emplace_back(chunkCode(d, c), chunkCode(d, c + 1u));
    std::vector<u16> fch(d.mFuncChunk, d.mFuncChunk + d.mFuncCount);
    std::vector<u16> tf(d.mTypeFunc, d.mTypeFunc + d.mTypeCount);
    std::vector<u32> sy(d.mSymbols, d.mSymbols + d.mTypeCount);
    std::vector<u16> cf(d.mColorFunc, d.mColorFunc + d.mTypeCount);
    const std::vector<u32> w = packBCP(chunks, fch, &d.mLayout,
                                       d.mFirstType, tf, sy, cf, {},
                                       classesOf(DReg::BP_BCP));
    check(w.size() * 4u == sizeof(DReg::BP_BCP) &&
          memcmp(w.data(), DReg::BP_BCP, sizeof(DReg::BP_BCP)) == 0,
          "symbols: packBCP == bcpasm.py's dreg blob");
  }
  // a damaged slot, checksum fixed
  const u32 n = sizeof(DReg::BP_BCP);
  const u32 os = bcpRd32(DReg::BP_BCP, BCPH_OFF_SYMBOLS);
  auto withSlot = [&](u32 t, u32 s) -> u32 {
    std::vector<u32> w(n / 4u);
    memcpy(w.data(), DReg::BP_BCP, n);
    u8 * b = (u8 *) w.data();
    memcpy(b + os + 4u * t, &s, 4u);    // (little-endian host)
    const u32 h = bcpChecksum(b, n);
    memcpy(b + BCPH_CHECKSUM, &h, 4u);
    BCPView v{};
    return openBCP(b, n, v);
  };
  check(withSlot(1u, symbolWord("Rx")) == 0u, "symbols: a new one is fine");
  check(withSlot(1u, NO_SYMBOL) == 0u, "symbols: none is fine");
  check(withSlot(1u, symbolWord("DR")) == BCP_BAD_SYMBOL,
        "symbols: one symbol twice");
  check(withSlot(0u, 0x00520044u) == BCP_BAD_SYMBOL,
        "symbols: a hole in a slot");
  check(withSlot(0u, 0x44434241u) == BCP_BAD_SYMBOL,
        "symbols: byte 3 not NUL");
  check(withSlot(0u, (u32) '7') == BCP_BAD_SYMBOL,
        "symbols: a leading digit");
  printf("symbols: dreg DR/Re, tests TW/_l9, damage refused\n");
}

/* Native DReg and Res, copied from ewp Physics.cpp (PHY_DREG,
   PHY_RES) with the bytecode type numbers, for testDReg. */
bool nativeDReg(Env & ew, u16 dreg, u16 res) {
  const u32 ngbsn = ew.between(1u, 4u);
  P4Atom & na = ew.atom(ngbsn);
  const u32 natype = na.getType();
  P4Atom & ca = ew.atom(0);
  if (natype == P4Atom::INACCESSIBLE_TYPE) {
    // DO NOTHING! DON'T GO THERE!
  } else if (natype == P4Atom::EMPTY_TYPE) {
    if (ew.oneIn(250u)) na = ca;
    else if (ew.oneIn(25u)) na = P4Atom::makeAtom(res);
    else std::swap(ca, na);
  } else if (natype == dreg) {
    if (ew.oneIn(20u)) na = P4Atom::makeEmptyAtom();
  } else if (ew.oneIn(40u)) {
    na = P4Atom::makeEmptyAtom();
    std::swap(ca, na);
  }
  return true;
}

bool nativeRes(Env & ew) {
  const u32 ngbsn = ew.between(1u, 4u);
  P4Atom & na = ew.atom(ngbsn);
  if (na.getType() == P4Atom::EMPTY_TYPE) std::swap(ew.atom(0), na);
  return true;
}

/* DReg and Res in xulam (physics/phys/dreg, dreg.phys)
   do exactly what the native ones do: same windows, same draws in the
   same order, over windows mixing empty, DReg, Res, another type and
   inaccessible sites.  And OP_NEW: verify refuses INACCESSIBLE, run
   checks the site. */
void testDReg() {
  namespace D = xulam::vm::DReg;
  xulam::vm::Machine vm{};
  const xulam::vm::Program progs[2] = {{&g_dreg, D::BP_FUNC_DReg},
                                      {&g_dreg, D::BP_FUNC_Res}};
  const u16 kinds[6] = {0u, 0u, D::BP_TYPE_DReg, D::BP_TYPE_Res, 4u,
                        P4Atom::INACCESSIBLE_TYPE};
  long runs = 0;
  u32 news = 0;
  for (int mode = 0; mode < 3; ++mode) {
    for (u32 seed = 1; seed <= 4000; ++seed) {
      for (int k = 0; k < 2; ++k) {
        Env n(seed * 104729u + (u32) mode, mode);
        Env b(seed * 104729u + (u32) mode, mode);
        u32 s = seed * 2654435761u + 7u;
        for (u32 i = 0; i < xulam::vm::SITES; ++i) {
          s ^= s << 13;
          s ^= s >> 17;
          s ^= s << 5;
          n.mW[i] = P4Atom::makeAtom(kinds[s % 6u]);
          // state on the others; an empty atom is the clean one (a
          // native swap moves the empty atom, bytecode makes a new one)
          if (kinds[s % 6u] != 0u) n.mW[i].mStg[0] = s;
        }
        n.mW[0] = P4Atom::makeAtom(k == 0 ? D::BP_TYPE_DReg
                                          : D::BP_TYPE_Res);
        n.mW[0].mStg[1] = seed;
        memcpy(b.mW, n.mW, sizeof(n.mW));
        u32 resBefore = 0;
        for (u32 i = 1; i <= 4u; ++i)
          resBefore += n.mW[i].getType() == D::BP_TYPE_Res;
        const bool rn = k == 0 ? nativeDReg(n, D::BP_TYPE_DReg,
                                            D::BP_TYPE_Res)
                               : nativeRes(n);
        bool rb = false;
        vm.mDraws = xulam::vm::Draws{};
        try {
          rb = vm.run(progs[k], b, 10'000u);
        } catch (const Fault &) {
          check(false, "bytecode DReg/Res faulted");
          continue;
        }
        check(rn == rb, "DReg/Res: results differ");
        check(sameWindow(n, b), k == 0 ? "DReg windows differ"
                                       : "Res windows differ");
        check(sameDraws(n, b, vm), "DReg/Res: draws differ");
        u32 resAfter = 0;
        for (u32 i = 1; i <= 4u; ++i)
          resAfter += b.mW[i].getType() == D::BP_TYPE_Res;
        news += k == 0 && resAfter > resBefore;
        ++runs;
      }
    }
  }
  check(news > 0u, "DReg: never made a Res (OP_NEW untested)");
  // OP_NEW: the type is checked once, by verify; the site at run time
  using namespace xulam::vm;
  const u8 P8 = OP_PUSH8;
  check(faultOf({P8, 41, OP_NEW, 3, 0, OP_HALT1}) == BF_SITE,
        "new: site 41");
  {
    RawImage ok({P8, 1, OP_NEW, 0xfe, 0x01, OP_HALT1}, nullptr);
    RawImage bad({P8, 1, OP_NEW, 0xff, 0x01, OP_HALT1}, nullptr);
    check(ok.bad == 0u, "new: type 510 verifies");
    check(bad.bad == BF_TYPE, "new: INACCESSIBLE (511) refused");
  }
  printf("dreg: %ld DReg/Res events match native, %u made a Res\n",
         runs, (unsigned) news);
}

/* GETEL/SETEL (arrays, 2026-12-08) and a run with preloaded operands
   whose result is left on the stack (the host's getColor call). */
/* Int slice 1 (2026-12-11): the signed ops behind ext, fit, and signed
   fields through getr/setr/addr ('EXT', FIT_*, REF_OFF_SIGNED). */
void testInts() {
  using namespace xulam::vm;
  const u8 P8 = OP_PUSH8;
  const u8 SG = (u8) REF_OFF_SIGNED;
  const u32 MAXI = 0x7fffffffu;
  const u32 MINI = 0x80000000u;
  auto neg = [](s32 v) { return (u32) v; };
  // the operands preloaded (a below b); -> the top, or 0xdead0000 | fault
  auto top = [](const std::vector<u8> & code, std::vector<u32> args) {
    RawImage ri(code, nullptr);
    if (ri.bad) return 0xdead0000u | ri.bad;
    Machine vm{};
    Env e(1u, 0);
    for (size_t i = 0; i < args.size(); ++i) vm.mStack[i] = args[i];
    try {
      vm.run(ri.prog, e, 1000u, (u32) args.size());
    } catch (const ::Fault & f) {
      return 0xdead0000u | f.code;
    }
    return vm.mDepth ? vm.mStack[vm.mDepth - 1u] : 0xdeadbeefu;
  };
  auto x = [&](u8 k, u32 a, u32 b) {
    return top({OP_EXT, k, OP_HALT1}, {a, b});
  };
  check(x(X_SADD, neg(-5), 3u) == neg(-2), "ints: sadd");
  check(x(X_SADD, MAXI, 1u) == MAXI, "ints: sadd saturates high");
  check(x(X_SADD, MINI, neg(-1)) == MINI, "ints: sadd saturates low");
  check(x(X_SSUB, MINI, 1u) == MINI, "ints: ssub saturates low");
  check(x(X_SSUB, 0u, MINI) == MAXI, "ints: 0 - INT_MIN saturates");
  check(x(X_SMUL, neg(-3), 4u) == neg(-12), "ints: smul");
  check(x(X_SMUL, 0x10000u, 0x10000u) == MAXI, "ints: smul saturates high");
  check(x(X_SMUL, neg(-0x10000), 0x10000u) == MINI,
        "ints: smul saturates low");
  check(x(X_SDIV, neg(-7), 2u) == neg(-3), "ints: sdiv truncates toward 0");
  check(x(X_SDIV, MINI, neg(-1)) == MAXI, "ints: INT_MIN / -1 saturates");
  check(x(X_SDIV, 1u, 0u) == (0xdead0000u | BF_DIVZERO), "ints: sdiv by 0");
  check(x(X_SMOD, neg(-7), 2u) == neg(-1), "ints: smod has the dividend's "
        "sign");
  check(x(X_SMOD, 7u, neg(-2)) == 1u, "ints: smod by a negative");
  check(x(X_SMOD, MINI, neg(-1)) == 0u, "ints: INT_MIN % -1");
  check(x(X_SMOD, 1u, 0u) == (0xdead0000u | BF_DIVZERO), "ints: smod by 0");
  check(x(X_SLT, neg(-1), 0u) == 1u && x(X_SLT, 0u, neg(-1)) == 0u,
        "ints: slt");
  // the bitwise ops (2027-01-01): whole words, never saturating
  check(x(X_AND, 0xff00ff0fu, 0x0ff0f0ffu) == 0x0f00f00fu, "bits: and");
  check(x(X_OR, 0xff000001u, 0xf0u) == 0xff0000f1u, "bits: or");
  check(x(X_XOR, 0x0f0f0f0fu, 0xffffffffu) == 0xf0f0f0f0u, "bits: xor");
  check(x(X_SHL, 0xc0000003u, 1u) == 0x80000006u &&
        x(X_SHL, 3u, 31u) == 0x80000000u && x(X_SHL, 1u, 32u) == 0u,
        "bits: shl, 32 or more gives 0");
  check(x(X_SHR, 0x80000000u, 31u) == 1u && x(X_SHR, MINI, 32u) == 0u &&
        x(X_SHR, MINI, 0xffffffffu) == 0u,
        "bits: shr is logical, 32 or more gives 0");
  check(top({OP_EXT, X_POPCOUNT, OP_HALT1}, {0x80010100u}) == 3u &&
        top({OP_EXT, X_POPCOUNT, OP_HALT1}, {0xffffffffu}) == 32u,
        "bits: popcount");
  check(top({OP_EXT, X_POPCOUNT, OP_HALT1}, {}) ==
        (0xdead0000u | BF_STACK_UNDER), "bits: popcount needs an operand");
  check(top({OP_EXT, X_SADD, OP_HALT1}, {1u}) ==
        (0xdead0000u | BF_STACK_UNDER), "ints: sadd needs two operands");
  {
    // ext K counts as one instruction (fuel, `.pb`, `.pt`): ext sadd,
    // push, ext slt, halt1 is four (20261211-035900 showed it as none)
    RawImage ri({OP_EXT, X_SADD, P8, 3, OP_EXT, X_SLT, OP_HALT1}, nullptr);
    Machine vm{};
    Env e(1u, 0);
    vm.mStack[0] = 1u;
    vm.mStack[1] = 2u;
    vm.run(ri.prog, e, 1000u, 2u);
    check(ri.bad == 0u && vm.mExecuted == 4u,
          "ints: an ext op counts as one instruction");
  }
  // fit W MODE
  auto fit = [&](u32 imm, u32 v) {
    return top({OP_FIT, (u8) imm, OP_HALT1}, {v});
  };
  const u32 SS = FIT_FROM_SIGNED | FIT_TO_SIGNED;
  check(fit(4u, 20u) == 15u && fit(4u, 9u) == 9u, "ints: fit 4 (uu)");
  check(fit(4u | SS, 9u) == 7u && fit(4u | SS, neg(-9)) == neg(-8) &&
        fit(4u | SS, neg(-3)) == neg(-3), "ints: fit 4 ss");
  check(fit(4u | FIT_FROM_SIGNED, neg(-3)) == 0u &&
        fit(4u | FIT_FROM_SIGNED, 20u) == 15u, "ints: fit 4 su");
  check(fit(4u | FIT_TO_SIGNED, 0xffffffffu) == 7u &&
        fit(32u | FIT_TO_SIGNED, 0xffffffffu) == MAXI &&
        fit(31u | FIT_TO_SIGNED, 0xffffffffu) == 0x3fffffffu &&
        fit(32u | FIT_TO_SIGNED, 5u) == 5u, "ints: fit us");
  check(fit(32u | SS, MINI) == MINI && fit(32u, 0xffffffffu) == 0xffffffffu,
        "ints: fit 32 leaves a value alone");
  // signed fields: R_LAYOUT member 1 is 4 bits at state bit 3 of type
  // 4; refEnv's site 2 holds 0xabcd, so those bits are 9 (-7 signed)
  {
    Env e = refEnv();
    u32 t = 0u;
    check(refRun({P8, 2, OP_BIND, 1, 0, OP_GETR, SG, 4, OP_HALT1}, e, &t)
          == 0u && t == neg(-7), "ints: getr sign-extends an Int field");
    check(refRun({P8, 2, OP_BIND, 1, 0, OP_GETR, 0, 4, OP_HALT1}, e, &t)
          == 0u && t == 9u, "ints: getr of the same bits, unsigned");
    check(refRun(cat(cat({P8, 2, OP_BIND, 1, 0}, push32(neg(-9))),
                     {OP_SETR, SG, 4, OP_HALT1}), e) == 0u &&
          getBits(e.mW[2], 3u, 4u) == 8u, "ints: setr clamps to -8");
    check(refRun({P8, 2, OP_BIND, 1, 0, P8, 9, OP_SETR, SG, 4, OP_HALT1}, e)
          == 0u && getBits(e.mW[2], 3u, 4u) == 7u, "ints: setr clamps to 7");
    check(refRun({P8, 2, OP_BIND, 1, 0, OP_ADDR, SG, 4, 0x80, OP_HALT1}, e)
          == 0u && getBits(e.mW[2], 3u, 4u) == 8u,
          "ints: addr saturates at -8");
    check(refRun({P8, 2, OP_BIND, 1, 0, OP_DUP, OP_ADDR, SG, 4, 3,
                  OP_GETR, SG, 4, OP_HALT1}, e, &t) == 0u && t == neg(-5),
          "ints: addr steps an Int field");
    check(refRun({P8, 2, OP_BIND, 1, 0, OP_ADDR, SG, 4, 127, OP_HALT1}, e)
          == 0u && getBits(e.mW[2], 3u, 4u) == 7u,
          "ints: addr saturates at 7");
    check((e.mW[2].mStg[0] & ~(15u << 3)) == (0xabcdu & ~(15u << 3)),
          "ints: only the field changed");
    // a local Int(4) inside a slot, through a local ref
    check(refRun({OP_ENTER, 0, 1, P8, 0x0c, OP_STOREL, 0, OP_REFL, 0,
                  OP_GETR, SG, 4, OP_HALT1}, e, &t) == 0u && t == neg(-4),
          "ints: getr sign-extends in a local slot");
    check(refRun({OP_ENTER, 0, 1, OP_REFL, 0, OP_DUP, OP_ADDR, SG, 6, 0xfd,
                  OP_GETR, SG, 6, OP_HALT1}, e, &t) == 0u && t == neg(-3),
          "ints: addr on a local Int(6)");
  }
  // verify
  check(top({OP_EXT, (u8) X_COUNT, OP_HALT1}, {1u, 2u}) ==
        (0xdead0000u | BF_OPCODE), "ints: verify: ext of no ExtOp");
  check(top({OP_FIT, 0, OP_HALT1}, {1u}) == (0xdead0000u | BF_INDEX) &&
        top({OP_FIT, 33, OP_HALT1}, {1u}) == (0xdead0000u | BF_INDEX),
        "ints: verify: fit width 0 or 33");
  check(top({OP_HALT0, OP_HALT0, OP_HALT0, OP_FIT}, {1u}) == (0xdead0000u | BF_PC),
        "ints: verify: truncated fit");
  check(refFault({P8, 4, OP_GETR, (u8) (SG | 80u), 1, OP_HALT1}) == BF_REF,
        "ints: verify: a signed off over 79");
  printf("ints: ext's signed ops, fit, signed fields\n");
}

/* The pool and the arena (VM 2 slice c, vm.h 'POOL AND ARENA'):
   alloc, its zeroing and its release at RET, bounds, the arena an
   engine must give, atom values, and what verify refuses. */
void testStorage() {
  using namespace xulam::vm;
  const u8 P8 = OP_PUSH8;
  const u8 ARENA = (u8) (ALLOC_ARENA >> 8);     // alloc's high byte
  const u8 EXT = OP_EXT;
  static u32 arena[Machine::ARENA_BYTES / 4u];
  // run function 0 of chunks (function i is chunk i), the arena given
  // or not; -> the top at the halt, or 0xdead0000 | fault
  auto run = [&](const std::vector<std::vector<u8>> & chunks, Env & e,
                 bool withArena = true) {
    std::vector<u16> f;
    for (u32 i = 0; i < chunks.size(); ++i) f.push_back((u16) i);
    RawImage ri(chunks, f, nullptr);
    if (ri.bad) return 0xdead0000u | ri.bad;
    Machine vm{};
    if (withArena) vm.setArena(arena);
    try {
      vm.run(ri.prog, e, 10'000u);
    } catch (const ::Fault & x) {
      return 0xdead0000u | x.code;
    }
    return vm.mDepth ? vm.mStack[vm.mDepth - 1u] : 0xdeadbeefu;
  };
  auto top = [&](const std::vector<u8> & code, bool withArena = true) {
    Env e(1u, 0);
    return run({code}, e, withArena);
  };

  // a field across a word boundary, in the pool and in the arena
  check(top({OP_ALLOC, 8, 0, OP_DUP, P8, 0xa5, OP_SETR, 28, 9,
             OP_GETR, 28, 9, OP_HALT1}) == 0xa5u, "storage: pool getr/setr");
  check(top({OP_ALLOC, 12, ARENA, OP_DUP, P8, 0xa5, OP_SETR, 60, 9,
             OP_GETR, 60, 9, OP_HALT1}) == 0xa5u, "storage: arena getr/setr");
  check(top({OP_ALLOC, 4, 0, OP_DUP, OP_ADDR, 0, 4, 100,
             OP_GETR, 0, 4, OP_HALT1}) == 15u, "storage: addr saturates");
  // a sub-ref adds bits; refs past the bump pointer fault
  check(top({OP_ALLOC, 8, 0, P8, 40, OP_ADD, OP_GETR, 0, 24, OP_HALT1})
        == 0u, "storage: a sub-ref");
  check(top({OP_ALLOC, 4, 0, OP_GETR, 30, 8, OP_HALT1}) ==
        (0xdead0000u | BF_REF), "storage: past the bump pointer");
  check(top({OP_ALLOC, 1, 0, OP_GETR, 8, 24, OP_HALT1}) == 0u,
        "storage: alloc rounds up to 4 bytes");
  // full: the pool's 128 bytes, the arena's 64 KB, and no arena at all
  check(top({OP_ALLOC, 128, 0, OP_ALLOC, 1, 0, OP_HALT1}) ==
        (0xdead0000u | BF_ALLOC), "storage: the pool is full");
  // (0x7fff bytes at a time, rounded up to 32 KB)
  const u8 MOST = 0x7f | ARENA;
  check(top({OP_ALLOC, 0xff, MOST, OP_ALLOC, 0xff, MOST, OP_GETR, 0, 8,
             OP_HALT1}) == 0u, "storage: all of the arena");
  check(top({OP_ALLOC, 0xff, MOST, OP_ALLOC, 0xff, MOST, OP_ALLOC, 1, ARENA,
             OP_HALT1}) == (0xdead0000u | BF_ALLOC),
        "storage: the arena is full");
  check(top({OP_ALLOC, 4, ARENA, OP_HALT1}, false) ==
        (0xdead0000u | BF_ALLOC), "storage: an engine gave no arena");
  // a callee's allocations die at its RET, and alloc zeroes what it
  // hands out again (the callee left 0xff there)
  {
    Env e(1u, 0);
    check(run({{OP_CALL, 1, 0, OP_CALL, 1, 0, OP_ALLOC, 128, 0,
                OP_GETR, 0, 8, OP_HALT1},
               {OP_ALLOC, 128, 0, P8, 0xff, OP_SETR, 0, 8, OP_RET}}, e)
          == 0u, "storage: released at RET, zeroed by alloc");
  }
  // an atom value: in from site 1, its type and a member at the
  // window's offsets, changed, out to site 2 (parity rebuilt)
  {
    Env e(1u, 0);
    e.mW[1] = P4Atom::makeAtom(20u);
    e.mW[1].mStg[0] = 0x12345678u;
    e.mW[1].mStg[1] = 0x9abcdef0u;
    e.mW[1].mData0 = 0x4321u;
    const std::vector<u8> in = {OP_ALLOC, 12, 0, OP_DUP, P8, 1, OP_SWAP,
                                EXT, (u8) X_ATOMIN};
    std::vector<u8> c = cat(in, {OP_DUP, OP_GETR, 0, 9, OP_HALT1});
    check(run({c}, e) == 20u, "storage: an atom value's type");
    c = cat(in, {OP_GETR, 16 + 4, 8, OP_HALT1});
    check(run({c}, e) == 0x67u, "storage: a member at the window's offset");
    c = cat(in, {OP_DUP, P8, 21, OP_SETR, 0, 9,
                 P8, 2, EXT, (u8) X_ATOMOUT, OP_HALT1});
    run({c}, e);
    check(e.mW[2].getType() == 21u && e.mW[2].isValid() &&
          e.mW[2].mStg[0] == 0x12345678u && e.mW[2].mStg[1] == 0x9abcdef0u &&
          e.mW[2].mData0 == 0x4321u, "storage: atomout, a new type");
    c = cat(in, {OP_DUP, OP_PUSH32, 0xff, 1, 0, 0, OP_SETR, 0, 9,
                 P8, 2, EXT, (u8) X_ATOMOUT, OP_HALT1});
    check(run({c}, e) == (0xdead0000u | BF_TYPE),
          "storage: atomout of INACCESSIBLE");
    check(run({{P8, 1, OP_ALLOC, 16, 0, OP_DUP, OP_ENTER, 3, 3,
                OP_LOADL, 0, OP_LOADL, 1, P8, 9, OP_ADD,
                EXT, (u8) X_ATOMIN, OP_LOADL, 1, OP_GETR, 9 + 20, 8,
                OP_HALT1}}, e) == 0x67u, "storage: an atom value at any bit");
    check(run({{P8, 1, OP_ALLOC, 12, 0, P8, 8, OP_ADD,
                EXT, (u8) X_ATOMIN, OP_HALT1}}, e) == (0xdead0000u | BF_REF),
          "storage: an atom value past what was allocated");
    // BCOPY: the window's state to storage at bit 5, its key checked
    const std::vector<u8> self = push32(makeRef(20u, 1u, 0u));
    c = cat(cat({OP_ALLOC, 16, 0, OP_ENTER, 1, 1}, self),
            {OP_LOADL, 0, P8, 5, OP_ADD, OP_BCOPY, 80, 0,
             OP_LOADL, 0, OP_GETR, 5 + 36, 32, OP_HALT1});
    check(run({c}, e) == ((0x9abcdef0u >> 4) | (0x4321u << 28)),
          "storage: bcopy, the window to storage");
    c[c.size() - 8u] = 81;              // (bcopy's count: 80 + 1)
    check(run({c}, e) == (0xdead0000u | BF_REF),
          "storage: bcopy past the state");
    check(run({{P8, 1, OP_REFL, 0, EXT, (u8) X_ATOMIN, OP_HALT1}}, e) ==
          (0xdead0000u | BF_LOCAL), "storage: refl outside a frame");
    check(run({{OP_ENTER, 0, 3, P8, 1, OP_REFL, 0, EXT, (u8) X_ATOMIN,
                OP_HALT1}}, e) == (0xdead0000u | BF_REF),
          "storage: atomin wants the pool or the arena");
  }
  // SITENUM (BCP version 13): (1, 0) is 4, east; (0, 1) is 3, south; (3, 3)
  // is outside
  check(top({P8, 1, OP_SITENUM, OP_HALT1}) == 4u &&
        top({P8, 1, P8, 16, OP_EXT, X_SHL, OP_SITENUM, OP_HALT1}) == 3u &&
        top({P8, 3, P8, 3, P8, 16, OP_EXT, X_SHL, OP_ADD, OP_SITENUM,
             OP_HALT1}) == 41u,
        "sitenum");

  // SITEXY (BCP version 14), the other way
  check(top({P8, 4, OP_SITEXY, OP_HALT1}) == 1u &&
        top({P8, 3, OP_SITEXY, OP_HALT1}) == 0x10000u &&
        top({P8, 41, OP_SITEXY, OP_HALT1}) == (0xdead0000u | BF_INDEX),
        "sitexy");

  // SYMMAP (BCP version 11): east (4) turned is south (3); symmetry 0, and
  // a site number that is none, as they are; no symmetry 8
  check(top({P8, 4, P8, 1, OP_SYMMAP, OP_HALT1}) == 3u &&
        top({P8, 4, P8, 0, OP_SYMMAP, OP_HALT1}) == 4u &&
        top({P8, 41, P8, 7, OP_SYMMAP, OP_HALT1}) == 41u &&
        top({P8, 4, P8, 8, OP_SYMMAP, OP_HALT1}) == (0xdead0000u | BF_INDEX),
        "symmap");
  // verify: 0 bytes, or more than the pool holds (the arena holds any)
  check(top({OP_ALLOC, 0, 0, OP_HALT1}) == (0xdead0000u | BF_ALLOC) &&
        top({OP_ALLOC, 129, 0, OP_HALT1}) == (0xdead0000u | BF_ALLOC) &&
        top({OP_BCOPY, 0, 0, OP_HALT1}) == (0xdead0000u | BF_REF),
        "storage: verify: alloc and bcopy sizes");
  printf("storage: pool and arena, %u + %u bytes, Machine %u bytes here\n",
         (unsigned) Machine::POOL_BYTES, (unsigned) Machine::ARENA_BYTES,
         (unsigned) sizeof(Machine));
}

/* IMAGE constants (VM 2 slice d, vm.h 'IMAGE'): getr through an IMAGE
   ref, its bounds, read-only, and verify's checks of the table. */
void testImage() {
  using namespace xulam::vm;
  const std::vector<u32> image = {0x12345678u, 0xdeadbeefu};
  auto run = [&](const std::vector<u8> & code,
                 const std::vector<u32> & img) -> u32 {
    std::vector<u32> blob = packBCP({code}, {0u}, nullptr, 0u, {}, {}, {},
                                    img);
    BCPView v{};
    const u32 bad = openBCP((const u8 *) blob.data(),
                            (u32) blob.size() * 4u, v);
    if (bad) return 0xdead0000u | bad;
    Machine vm{};
    Env e(1u, 0);
    try {
      vm.run(Program{&v, 0u}, e, 1000u);
    } catch (const ::Fault & x) {
      return 0xdead0000u | x.code;
    }
    return vm.mDepth ? vm.mStack[vm.mDepth - 1u] : 0xdeadbeefu;
  };
  auto ref = [](u32 bit) { return push32(makeMemRef(REGION_IMAGE, bit)); };
  check(run(cat(ref(32), {OP_GETR, 0, 32, OP_HALT1}), image) == 0xdeadbeefu,
        "image: a word");
  check(run(cat(ref(28), {OP_GETR, 0, 8, OP_HALT1}), image) == 0xf1u,
        "image: across words");
  check(run(cat(ref(60), {OP_GETR, 0, 8, OP_HALT1}), image) ==
        (0xdead0000u | BF_REF), "image: past its end");
  check(run(cat(ref(0), {OP_GETR, 0, 8, OP_HALT1}), {}) ==
        (0xdead0000u | BF_REF), "image: a phys with none");
  check(run(cat(ref(0), {OP_PUSH8, 1, OP_SETR, 0, 8, OP_HALT1}), image) ==
        (0xdead0000u | BF_REF), "image: read-only (setr)");
  check(run(cat(ref(0), {OP_ADDR, 0, 8, 1, OP_HALT1}), image) ==
        (0xdead0000u | BF_REF), "image: read-only (addr)");
  // verify: the count a multiple of 4, and the bytes inside the blob
  for (u8 count : {(u8) 6u, (u8) 12u}) {
    std::vector<u32> blob = packBCP({{OP_HALT1}}, {0u}, nullptr, 0u, {},
                                    {}, {}, image);
    u8 * b = (u8 *) blob.data();
    const u32 n = (u32) blob.size() * 4u;
    b[bcpRd32(b, BCPH_OFF_IMAGE)] = count;
    const u32 h = bcpChecksum(b, n);
    memcpy(b + BCPH_CHECKSUM, &h, 4u);  // (little-endian host)
    BCPView v{};
    check(openBCP(b, n, v) == BCP_BAD_TABLE,
          count == 6u ? "image: verify: a count not /4"
                      : "image: verify: a count past the blob");
  }
  printf("image: read-only constants in the blob\n");
}

void testArrays() {
  using namespace xulam::vm;
  const u8 P32 = OP_PUSH32;
  const u8 P8 = OP_PUSH8;
  // run code with nargs preloaded operands; -> the top at the halt, or
  // 0xdead0000 | fault
  auto top = [](const std::vector<u8> & code, std::vector<u32> args = {}) {
    RawImage ri(code, nullptr);
    if (ri.bad) return 0xdead0000u | ri.bad;
    Machine vm{};
    Env e(1u, 0);
    for (size_t i = 0; i < args.size(); ++i) vm.mStack[i] = args[i];
    try {
      vm.run(ri.prog, e, 1000u, (u32) args.size());
    } catch (const ::Fault & f) {       // (not xulam::vm::Fault)
      return 0xdead0000u | f.code;
    }
    return vm.mDepth ? vm.mStack[vm.mDepth - 1u] : 0xdeadbeefu;
  };
  // 0xAARRGGBB as 4 x 8 bits: element 0 is A (the most significant)
  const std::vector<u8> argb = {P32, 0x44, 0x33, 0x22, 0x11};  // 0x11223344
  for (u32 i = 0; i < 4u; ++i) {
    std::vector<u8> c = argb;
    c.insert(c.end(), {P8, (u8) i, OP_GETEL, 8, 4, OP_HALT1});
    check(top(c) == 0x11u * (i + 1u), "getel 8 4: element i");
  }
  {
    std::vector<u8> c = argb;
    c.insert(c.end(), {P8, 2, P8, 0xab, OP_SETEL, 8, 4, OP_HALT1});
    check(top(c) == 0x1122ab44u, "setel 8 4: element 2");
    c = argb;
    c.insert(c.end(), {P8, 0, P8, 0x7f, OP_SETEL, 4, 2, OP_HALT1});
    check(top(c) == 0x112233f4u,
          "setel 4 2: saturates to 4 bits, element 0 high");
    c = argb;
    c.insert(c.end(), {P8, 31, P8, 1, OP_SETEL, 1, 32, OP_HALT1});
    check(top(c) == 0x11223345u, "setel 1 32: element 31 is bit 0");
  }
  {
    std::vector<u8> c = argb;
    c.insert(c.end(), {P8, 4, OP_GETEL, 8, 4, OP_HALT1});
    check(top(c) == (0xdead0000u | BF_INDEX), "getel: index 4 of 4");
    c = argb;
    c.insert(c.end(), {P8, 3, P8, 0, OP_SETEL, 8, 3, OP_HALT1});
    check(top(c) == (0xdead0000u | BF_INDEX), "setel: index 3 of 3");
    check(top({P8, 0, P8, 0, OP_GETEL, 8, 5, OP_HALT1}) ==
          (0xdead0000u | BF_INDEX), "verify: getel 8 x 5 is over 32 bits");
    check(top({P8, 0, P8, 0, OP_GETEL, 0, 4, OP_HALT1}) ==
          (0xdead0000u | BF_INDEX), "verify: getel 0-bit elements");
    check(top({P8, 0, P8, 0, P8, 0, OP_SETEL, 8, 0, OP_HALT1}) ==
          (0xdead0000u | BF_INDEX), "verify: setel no elements");
    check(top({OP_GETEL, 8, 4, OP_HALT1}) ==
          (0xdead0000u | BF_STACK_UNDER), "getel: stack under");
  }
  // mul saturates; div and mod are unsigned and fault on 0 (2026-12-08)
  check(top({P8, 7, P8, 6, OP_MUL, OP_HALT1}) == 42u, "mul");
  check(top({P32, 0, 0, 1, 0, P32, 0, 0, 1, 0, OP_MUL, OP_HALT1}) ==
        0xffffffffu, "mul saturates (2^16 * 2^16)");
  check(top({P8, 200, P8, 7, OP_DIV, OP_HALT1}) == 28u, "div");
  check(top({P8, 200, P8, 7, OP_MOD, OP_HALT1}) == 4u, "mod");
  check(top({P8, 1, P8, 0, OP_DIV, OP_HALT1}) ==
        (0xdead0000u | BF_DIVZERO), "div by 0 faults");
  check(top({P8, 1, P8, 0, OP_MOD, OP_HALT1}) ==
        (0xdead0000u | BF_DIVZERO), "mod by 0 faults");
  check(top({P8, 1, OP_MUL, OP_HALT1}) ==
        (0xdead0000u | BF_STACK_UNDER), "mul: stack under");
  // preloaded operands: the selector arrives as the stack's only value
  check(top({P8, 1, OP_ADD, OP_HALT1}, {41u}) == 42u, "nargs: preloaded");
  check(top({OP_HALT1}, {7u, 8u}) == 8u, "nargs: depth at the halt");
}

/* The mix phys (Mixer, physics/phys/mix): one event each way, with
   draws always the lowest (mode 1: between gives lo, oneIn true), so
   n = 1.  Hue r, g, b are bits 0..7, 8..15, 16..23. */
P4Atom mixer(u32 r, u32 g, u32 b,
             u32 type = xulam::vm::Mix::BP_TYPE_Mixer) {
  P4Atom a = P4Atom::makeAtom(type);
  a.mStg[0] = r | g << 8 | b << 16;
  return a;
}

/* MixerU, Mixer's A/B twin with the Unsigned color step: the same
   answers as Mixer's, at both ends of the step's clamp. */
void testMixU() {
  using namespace xulam::vm;
  const u32 types[2] = {Mix::BP_TYPE_Mixer, Mix::BP_TYPE_MixerU};
  const u16 funcs[2] = {Mix::BP_FUNC_Mixer, Mix::BP_FUNC_MixerU};
  for (u32 k = 0u; k < 2u; ++k) {
    const Program p = {&g_mix, funcs[k]};
    const u32 t = types[k];
    // blend then nudge by -4: (101,0,50)+(200,100,51) -> 147, 46, 47;
    // (1,0,9)+(2,0,0) -> 2, 0, 5 -> 0 (clamped), 0, 1
    const u32 in[2][6] = {{101u, 0u, 50u, 200u, 100u, 51u},
                          {1u, 0u, 9u, 2u, 0u, 0u}};
    const u32 out[2] = {147u | 46u << 8 | 47u << 16, 0u | 0u << 8 | 1u << 16};
    for (u32 c = 0u; c < 2u; ++c) {
      Env e(1u, 1);
      fillWindow(e, 1u);
      e.mW[0] = mixer(in[c][0], in[c][1], in[c][2], t);
      e.mW[1] = mixer(in[c][3], in[c][4], in[c][5], t);
      Machine vm{};
      try {
        check(vm.run(p, e, 10'000u), "mixU: blend commits");
      } catch (const ::Fault & f) {
        check(false, "mixU: blend faulted");
      }
      check(e.mW[0].mStg[0] == out[c],
            k ? "mixU: MixerU blends and steps as Mixer does"
              : "mixU: Mixer's answer for the twin");
    }
  }
  printf("mix: MixerU, the Unsigned-step twin, agrees with Mixer\n");
}

void testMix() {
  using namespace xulam::vm;
  const Program p = {&g_mix, Mix::BP_FUNC_Mixer};
  {
    // a Mixer at ew[1]: sums 301, 100, 101; self gets the halves
    // rounded up (151, 50, 51), the neighbor rounded down (150, 50, 50),
    // so the pair's total is kept; then the 1-in-50 nudge (always,
    // here) steps self by between(0, 8) - 4 = -4
    Env e(1u, 1);
    fillWindow(e, 1u);
    e.mW[0] = mixer(101u, 0u, 50u);
    e.mW[1] = mixer(200u, 100u, 51u);
    Machine vm{};
    try {
      check(vm.run(p, e, 10'000u), "mix: blend commits");
    } catch (const ::Fault & f) {
      check(false, "mix: blend faulted");
    }
    check(e.mW[1].mStg[0] == (150u | 50u << 8 | 50u << 16),
          "mix: blend writes the neighbor through a reference");
    check(e.mW[0].mStg[0] == (147u | 46u << 8 | 47u << 16),
          "mix: blend (halves rounded up) and nudge write self");
  }
  {
    // ew[1] empty: randomize (between gives 0) makes the child's hue in
    // a local Hue, the copy goes there, and the hue goes into it through
    // the cast (references slice 4); self stays as it was
    Env e(1u, 1);
    fillWindow(e, 1u);
    e.mW[0] = mixer(100u, 0u, 50u);
    e.mW[1] = P4Atom::makeEmptyAtom();
    Machine vm{};
    try {
      check(vm.run(p, e, 10'000u), "mix: growth commits");
    } catch (const ::Fault & f) {
      check(false, "mix: growth faulted");
    }
    check(e.mW[1].getType() == Mix::BP_TYPE_Mixer &&
          e.mW[1].mStg[0] == 0u,
          "mix: the copy's hue, from a local Hue through a cast");
    check(e.mW[0].mStg[0] == (100u | 0u << 8 | 50u << 16),
          "mix: growth leaves self's hue alone");
  }
  {
    Machine vm{};
    u32 argb = 0u;
    u32 why = 0u;
    check(runColor(vm, g_mix, mixer(1u, 2u, 3u), 0u, argb, &why) &&
          argb == 0xff010203u, "mix: getColor through Hue.argb()");
  }
  // random events in random windows (Mixers, empties and type 4s):
  // never a fault, every event commits, only Mixers' and empties'
  // sites change
  u32 faults = 0u;
  u32 grew = 0u;
  for (u32 seed = 1u; seed <= 3000u; ++seed) {
    Env e(seed * 7919u, 0);
    fillWindow(e, seed);
    for (u32 i = 1u; i < SITES; i += 3u)
      e.mW[i] = mixer(seed & 255u, i * 7u, (seed * i) & 255u);
    e.mW[0] = mixer(seed & 255u, 0u, 255u);
    const Env before = e;
    Machine vm{};
    try {
      check(vm.run(p, e, 10'000u), "mix: a random event commits");
    } catch (const ::Fault & f) {
      ++faults;
      continue;
    }
    for (u32 i = 0u; i < SITES; ++i) {
      const u32 t = before.mW[i].getType();
      if (memcmp(&e.mW[i], &before.mW[i], sizeof(P4Atom)) == 0) continue;
      check(t == Mix::BP_TYPE_Mixer || t == 0u,
            "mix: only Mixers and empty sites change");
      if (t == 0u) ++grew;
    }
  }
  check(faults == 0u, "mix: no faults in random events");
  check(grew > 0u, "mix: random events grow into empty sites");
  printf("mix: Mixer blends and grows through references\n");
}

int main() {
  testMix();
  testMixU();
  testArrays();
  testInts();
  testBCP();
  testSymbols();
  testEquivalence();
  testDReg();
  testFaults();
  testRefs();
  testLocalRefs();
  testStorage();
  testImage();
  testBits();
  testTestPhys();
  testBench();
  testCodeCache();
  if (g_bad) {
    printf("bytephys_test: %d FAILED\n", g_bad);
    return 1;
  }
  printf("bytephys_test: all checks passed\n");
  return 0;
}
