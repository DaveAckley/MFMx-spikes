// SPDX-License-Identifier: GPL-3.0-or-later
// bytephys_test.cpp -- native test of the bytecode physics spike:
// srcs/shared/include/BytePhys.h (the machine), BytePrograms.h (BFB1 and
// BFB4, compiled from physics/phys/bfb/*.xulam by xulam, assembled
// by physics/bcpasm/bcpasm.py) against NativeFB.h (the EWP's native
// FB1/FB4, the very same code Physics.cpp runs).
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
//   * the compiler: test-only xulam programs (physics/phys/tests)
//     for what FB1/FB4 do not use -- value methods, recursion, narrow
//     and Bool params/returns/locals, while/break/continue, || ! and
//     comparisons as values, shadowing, is, ew copies, short-circuit
//     draws -- each checked against its hand-computed results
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
#include "BytePhysTests.h"   // test-only physics, physics/phys/tests
#include "ByteBench.h"       // microbenchmark, physics/bcpasm/benchgen.py
#include "ByteDReg.h"        // DReg + Res, physics/phys/dreg
#include "ByteMix.h"         // Mixer, physics/phys/mix (references)
#include "NativeFB.h"
#include "ByteCache.h"         // fast-RAM program cache (EWP)
#include "ByteColor.h"         // getColor on the host
#include "HostColors.h"        // ... with its shared table
#include <string>

using namespace MFM;

namespace {

int g_bad = 0;

/* The generated BCP blobs, opened once (as the EWP does in initB). */
BytePhys::BCPView openOrDie(const u8 * b, u32 n, const char * what) {
  BytePhys::BCPView v{};
  if (const u32 bad = BytePhys::openBCP(b, n, v)) {
    printf("FAIL: %s does not open (%u)\n", what, bad);
    exit(1);
  }
  return v;
}
const BytePhys::BCPView g_phys =
  openOrDie(BytePhys::BP_BCP, sizeof(BytePhys::BP_BCP), "BP_BCP");
const BytePhys::BCPView g_tests =
  openOrDie(BytePhys::Tests::BP_BCP, sizeof(BytePhys::Tests::BP_BCP),
            "Tests::BP_BCP");
const BytePhys::BCPView g_bench =
  openOrDie(BytePhys::Bench::BP_BCP, sizeof(BytePhys::Bench::BP_BCP),
            "Bench::BP_BCP");
const BytePhys::BCPView g_dreg =
  openOrDie(BytePhys::DReg::BP_BCP, sizeof(BytePhys::DReg::BP_BCP),
            "DReg::BP_BCP");
const BytePhys::BCPView g_mix =
  openOrDie(BytePhys::Mix::BP_BCP, sizeof(BytePhys::Mix::BP_BCP),
            "Mix::BP_BCP");
const BytePhys::Program PROG_BFB1 = {&g_phys, BytePhys::BP_FUNC_BFB1};
const BytePhys::Program PROG_BFB4 = {&g_phys, BytePhys::BP_FUNC_BFB4};
BytePhys::Program testProg(u16 f) { return {&g_tests, f}; }
BytePhys::Program benchProg(u16 f) { return {&g_bench, f}; }

void check(bool ok, const char * what) {
  if (!ok) {
    if (g_bad < 20) printf("FAIL: %s\n", what);
    ++g_bad;
  }
}

struct Fault {
  u32 code;
};

/* A deterministic random stream: mode 0 xorshift, 1 always the lowest
   value (oneIn always true), 2 always the highest (oneIn always false). */
struct Env {
  P4Atom mW[BytePhys::SITES];
  u32 mState;
  int mMode;
  std::vector<u32> mDraws;              // every draw, to compare order
  int mSplats;

  Env(u32 seed, int mode) : mState(seed | 1u), mMode(mode), mSplats(0) { }

  u32 create(u32 n) {
    u32 r;
    if (mMode == 1) r = 0u;
    else if (mMode == 2) r = n - 1u;
    else {
      mState ^= mState << 13;
      mState ^= mState >> 17;
      mState ^= mState << 5;
      r = mState % n;
    }
    mDraws.push_back(r);
    return r;
  }

  P4Atom & atom(u32 sn) { return mW[sn]; }
  u32 between(u32 lo, u32 hi) { return create(hi - lo + 1u) + lo; }
  bool oneIn(u32 n) { return create(n) < 1u; }
  void splat() { ++mSplats; }
  [[noreturn]] void fault(u32 f) { throw Fault{f}; }
};

bool sameWindow(const Env & a, const Env & b) {
  return memcmp(a.mW, b.mW, sizeof(a.mW)) == 0;
}

/* centerType: the bytecode programs only accept their own element type
   at the center (getm faults otherwise); native does not look. */
void fillWindow(Env & e, u32 seed, u16 centerType = 4u) {
  u32 s = seed * 2654435761u + 1u;
  for (u32 i = 0; i < BytePhys::SITES; ++i) {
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
  BytePhys::Machine vm{};
  u64 insns[2] = {0, 0};
  u32 maxInsns[2] = {0, 0};
  long runs[2] = {0, 0};
  for (int mode = 0; mode < 3; ++mode) {
    for (u32 seed = 1; seed <= 3000; ++seed) {
      for (int fb = 0; fb < 2; ++fb) {
        Env n(seed * 7919u + (u32) mode, mode);
        Env b(seed * 7919u + (u32) mode, mode);
        const u16 ct = fb == 0 ? BytePhys::BP_TYPE_BFB1
                               : BytePhys::BP_TYPE_BFB4;
        fillWindow(n, seed, ct);
        fillWindow(b, seed, ct);
        const bool rn = fb == 0 ? nativeFB1(n) : nativeFB4(n);
        bool rb = false;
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
        check(n.mDraws == b.mDraws, "random draws differ (count or order)");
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
  const BytePhys::BCPView & img = g_phys;
  printf("image: %u bytes, %u chunks, %u functions; machine %zu bytes\n",
         (unsigned) img.mChunkStart[img.mChunkCount],
         (unsigned) img.mChunkCount, (unsigned) img.mFuncCount,
         sizeof(BytePhys::Machine));
}

/* Pack a BCP blob as bcpasm.py's pack_bcp does (BytePhys.h 'BCP'), from
   chunks back to back, fchunks[f] = function f's first chunk, a layout
   (or none) and a type table (first type, entry functions). */
std::vector<u32> packBCP(const std::vector<std::vector<u8>> & chunks,
                         const std::vector<u16> & fchunks,
                         const BytePhys::Layout * lay,
                         u16 firstType = 0u,
                         const std::vector<u16> & tfunc = {},
                         const std::vector<u32> & syms = {},
                         const std::vector<u16> & cfunc = {}) {
  using namespace BytePhys;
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
    starts.push_back((u16) at);
    body.insert(body.end(), c.begin(), c.end());
    at += (u32) c.size();
  }
  starts.push_back((u16) at);
  pad();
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
  b.insert(b.end(), body.begin(), body.end());
  w32(BCPH_CHECKSUM, bcpChecksum(b.data(), size));
  std::vector<u32> words(size / 4u);    // 4-aligned storage
  memcpy(words.data(), b.data(), size);
  return words;
}

/* A hand-made image, packed and opened; bad = what openBCP said (then
   the image must not run).  Not copyable (img points into blob). */
struct RawImage {
  std::vector<u32> blob;
  BytePhys::BCPView img{};
  BytePhys::Program prog;
  u32 bad;

  RawImage(const std::vector<std::vector<u8>> & chunks,
           const std::vector<u16> & fchunks, const BytePhys::Layout * lay)
    : blob(packBCP(chunks, fchunks, lay)) {
    bad = BytePhys::openBCP((const u8 *) blob.data(),
                            (u32) (blob.size() * 4u), img);
    prog = {&img, 0u};
  }

  RawImage(const std::vector<u8> & one, const BytePhys::Layout * lay)
    : RawImage(std::vector<std::vector<u8>>{one}, std::vector<u16>{0u},
               lay) { }

  RawImage(const RawImage &) = delete;
};

/* A hand-made layout for the member tests: member 0 is 4 bits at state
   bit 3 of type 4, member 1 is 8 bits at 28 (straddles mStg[0]/mStg[1])
   of type 4 and 3 bits at 77 (top of mData0) of type 9. */
const BytePhys::MemberRef T_REFS[2] = {{0u, 1u}, {1u, 2u}};
const BytePhys::MemberAt T_ATS[3] = {{4u, 3u, 4u}, {4u, 28u, 8u},
                                     {9u, 77u, 3u}};
const BytePhys::Layout T_LAYOUT = {T_REFS, 2u, T_ATS};

u32 faultOfImage(const RawImage & ri, u32 fuel = 10'000u,
                 u16 centerType = 4u) {
  BytePhys::Machine vm{};
  const BytePhys::Program & p = ri.prog;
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
            const BytePhys::Layout * lay = &T_LAYOUT, u16 centerType = 4u) {
  RawImage ri(code, lay);
  return faultOfImage(ri, fuel, centerType);
}

void testFaults() {
  using namespace BytePhys;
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
  check(faultOf({OP_CALL, 0, 0, OP_HALT1}) == BF_CALL_OVER,
        "runaway recursion");
  check(faultOf({OP_CALL, 0, 0}) == BF_PC, "call with nothing to return to");
  check(faultOf({OP_JMP, 3, OP_PUSH8, 1, OP_HALT1}) == BF_PC,
        "jump into an immediate");
  check(faultOf({OP_JZ, 0}) == BF_PC, "jz as the last instruction");
  check(faultOf({}) == BF_PC, "empty program");
  check(faultOf({OP_HALT0, 0xee}) == BF_OPCODE,
        "bad opcode where control never goes");
  check(faultOf({0xee}) == BF_OPCODE, "bad opcode");
  check(faultOf({OP_JMP, 9}) == BF_PC, "jump past the end");
  check(faultOf({P8, 1}) == BF_PC, "running off the end");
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
  check(faultOf({OP_GETM, 0}) == BF_PC, "truncated member id");
  check(faultOf({P8, 0, OP_GETM, 0, 0, OP_HALT1}) == 0u, "a good getm");
  check(faultOf({OP_LOADL, 0, OP_HALT1}) == BF_LOCAL, "loadl, no frame");
  check(faultOf({OP_ENTER, 0, 2, P8, 1, OP_STOREL, 2, OP_HALT1})
        == BF_LOCAL, "storel past the frame");
  check(faultOf({OP_ENTER, 2, 1, OP_HALT1}) == BF_FRAME, "nargs > nlocals");
  check(faultOf({OP_ENTER, 0, 33, OP_HALT1}) == BF_FRAME,
        "frame bigger than all locals");
  check(faultOf({OP_ENTER, 1, 1, OP_HALT1}) == BF_STACK_UNDER,
        "enter with a missing argument");
  check(faultOf({OP_ENTER, 0, 8, OP_CALL, 0, 0, OP_HALT1}) == BF_FRAME,
        "recursion runs out of locals");
  check(faultOf({OP_ENTER, 1}) == BF_PC, "truncated enter");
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
    std::vector<u8> big(BytePhys::CHUNK_MAX, OP_DUP);
    big[0] = OP_JMP;
    big[1] = (u8) (BytePhys::CHUNK_MAX - 1u);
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
const BytePhys::MemberRef R_REFS[3] = {{0u, 1u}, {1u, 1u}, {2u, 2u}};
const BytePhys::MemberAt R_ATS[4] = {{4u, 0u, 0u}, {4u, 3u, 4u},
                                     {4u, 8u, 0u}, {9u, 40u, 0u}};
const BytePhys::Layout R_LAYOUT = {R_REFS, 3u, R_ATS};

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
  BytePhys::Machine vm{};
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
  return {BytePhys::OP_PUSH32, (u8) v, (u8) (v >> 8), (u8) (v >> 16),
          (u8) (v >> 24)};
}

std::vector<u8> cat(std::vector<u8> a, const std::vector<u8> & b) {
  a.insert(a.end(), b.begin(), b.end());
  return a;
}

void testRefs() {
  using namespace BytePhys;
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
    check(refRun({P8, 4, OP_GETR, 3, 4, OP_HALT1}, e, &top) == 0u &&
          top == ((e.mW[0].mStg[0] >> 3) & 15u),
          "refs: self's ref is its type number");
    check(refRun(cat(cat({P8, 2, OP_BIND, 0, 0}, push32(3u << 16)),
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
  check(refFault({P8, 9, OP_GETR, 0, 4, OP_HALT1}) == BF_TYPE,
        "refs: a ref to another type faults");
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
  check(refFault({P8, 4, OP_ADDR, 0, 4}) == BF_PC,
        "refs: verify: truncated addr");
  printf("refs: bind, cast, getr, setr, addr and their faults\n");
}

/* Refs to local slots (references slice 4, BytePhys.h 'LOCAL REFS'):
   refl, getr/setr/addr through them, a callee writing its caller's
   local, and the faults. */
void testLocalRefs() {
  using namespace BytePhys;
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
                       push32(4u << 16)),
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
  check(refFault({OP_ENTER, 0, 1, OP_REFL, 32, OP_HALT1}) == BF_LOCAL,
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
  using namespace BytePhys;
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
  BytePhys::Machine vm{};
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
P4Atom runTest(const BytePhys::Program & p, u16 type, Env & e) {
  BytePhys::Machine vm{};
  e.mW[0] = P4Atom::makeAtom(type);
  try {
    check(vm.run(p, e, 10'000u), "test program commits");
  } catch (const Fault & f) {
    printf("FAIL: test program faulted %u\n", f.code);
    ++g_bad;
  }
  return e.mW[0];
}

void testCompiler() {
  using namespace BytePhys;
  using namespace BytePhys::Tests;
  {
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TMETHODS), BP_TYPE_TMETHODS, e);
    check(getBits(a, 0u, 16u) == 15u, "methods: recursive sum(5)");
    check(getBits(a, 16u, 16u) == 18u, "methods: max with params");
    check(getBits(a, 32u, 16u) == 15u, "methods: Unsigned(4) param clamps");
    check(getBits(a, 48u, 16u) == 15u, "methods: Unsigned(4) return clamps");
    check(getBits(a, 64u, 16u) == 2u, "methods: Bool returns");
  }
  {
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TLOOPS), BP_TYPE_TLOOPS, e);
    check(getBits(a, 0u, 16u) == 5u, "loops: for with || && !");
    check(getBits(a, 16u, 16u) == 7u, "loops: while(true) + break");
    check(getBits(a, 32u, 16u) == 25u, "loops: continue");
    check(getBits(a, 48u, 16u) == 3u, "loops: comparisons as values");
    check(getBits(a, 64u, 16u) == 8u, "loops: break leaves the inner loop");
  }
  {
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TLOCALS), BP_TYPE_TLOCALS, e);
    check(getBits(a, 0u, 16u) == 18u, "locals: Unsigned(4) saturates");
    check(getBits(a, 16u, 16u) == 3u, "locals: shadowing");
    check(getBits(a, 32u, 16u) == 16u,
          "locals: re-zeroed in a loop; Bool local");
    check(getBits(a, 48u, 32u) == 0xffffffffu, "locals: 32-bit saturation");
  }
  {
    Env e(1u, 0);
    fillWindow(e, 1u);
    e.mW[1] = P4Atom::makeEmptyAtom();
    e.mW[2] = P4Atom::makeAtom(BP_TYPE_TWINDOW);
    e.mW[3] = P4Atom::makeAtom(BP_TYPE_TLOOPS);
    e.mW[3].mStg[1] = 0x12345678u;
    e.mW[4] = P4Atom::makeAtom(4u);
    e.mW[6] = P4Atom::makeAtom(4u);
    const P4Atom three = e.mW[3];
    const P4Atom a = runTest(testProg(BP_FUNC_TWINDOW), BP_TYPE_TWINDOW, e);
    check(getBits(a, 0u, 4u) == 15u, "window: Unsigned(4) member saturates");
    check(getBits(a, 4u, 1u) == 1u, "window: Bool member stores 1");
    check(getBits(a, 5u, 8u) == 31u, "window: is tests, short circuits");
    check(e.mDraws.size() == 1u, "window: exactly one random draw");
    check(memcmp(&e.mW[5], &three, sizeof three) == 0, "window: ew[5] = ew[3]");
    check(e.mW[6].isEmpty(), "window: ew[6] = Empty");
    check(memcmp(&e.mW[7], &e.mW[0], sizeof a) == 0, "window: ew[7] = self");
  }
  {
    Env e(1u, 0);
    fillWindow(e, 1u);
    e.mW[2] = P4Atom::makeAtom(BP_TYPE_TINCDEC);
    e.mW[3] = P4Atom::makeAtom(BP_TYPE_TINCDEC);
    e.mW[6] = P4Atom::makeAtom(4u);
    const P4Atom a = runTest(testProg(BP_FUNC_TINCDEC), BP_TYPE_TINCDEC, e);
    check(getBits(a, 0u, 16u) == 59u, "incdec: ++/-- on locals");
    check(getBits(a, 16u, 16u) == 64u, "incdec: ++/-- on members");
    check(getBits(a, 32u, 16u) == 5u, "incdec: is Self; c++ as an argument");
    check(getBits(a, 48u, 4u) == 15u, "incdec: a narrow member saturates");
    check(e.mDraws.size() == 1u, "incdec: exactly one random draw");
    check(e.mW[5].getType() == BP_TYPE_TINCDEC,
          "incdec: ew[5] = Self.instanceof");
    check(e.mW[6].isEmpty(), "incdec: ew[6] = Empty.instanceof");
  }
  {
    // references, slice 1 (2026-12-10): aliases into self
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TREFS), BP_TYPE_TREFS, e);
    check(getBits(a, 0u, 8u) == 255u, "refs: += through a quark ref saturates");
    check(getBits(a, 8u, 8u) == 5u, "refs: ++ and += through refs");
    check(getBits(a, 16u, 4u) == 2u, "refs: -- through an Unsigned(4) ref");
    check(getBits(a, 20u, 16u) == 268u,
          "refs: a local hides a ref; a ref in a method");
    check(getBits(a, 36u, 1u) == 1u, "refs: a Bool ref");
    check(getBits(a, 37u, 32u) == 0x00121300u, "refs: an ARGB ref");
  }
  {
    // references, slice 2 (2026-12-10): runtime refs, the checked cast
    Env e(1u, 0);
    fillWindow(e, 1u);
    e.mW[1] = P4Atom::makeAtom(BP_TYPE_TREFS);
    e.mW[1].mStg[0] = 3u << 16;         // nest.n = 3
    e.mW[2] = P4Atom::makeAtom(BP_TYPE_TCASTS);
    const P4Atom a = runTest(testProg(BP_FUNC_TCASTS), BP_TYPE_TCASTS, e);
    const P4Atom & t = e.mW[1];
    check(getBits(t, 20u, 16u) == 1000u, "casts: write another atom's member");
    check(getBits(t, 8u, 8u) == 7u, "casts: += through a runtime ref");
    check(getBits(t, 16u, 4u) == 0u, "casts: -= saturates at 0");
    check(getBits(t, 36u, 1u) == 1u, "casts: a Bool through a runtime ref");
    check(getBits(t, 0u, 8u) == 9u, "casts: an alias through a runtime ref");
    check(getBits(e.mW[2], 16u, 8u) == 77u, "casts: a sub-reference");
    check(getBits(e.mW[2], 8u, 8u) == 1u, "casts: a quark reference");
    check(getBits(a, 0u, 8u) == 100u, "casts: (Self &) ew[0]");
    check(getBits(a, 8u, 8u) == 9u, "casts: read through an alias");
  }
  {
    // references, slice 3 (2026-12-10): quark methods, ref parameters
    Env e(1u, 0);
    fillWindow(e, 1u);
    e.mW[1] = P4Atom::makeAtom(BP_TYPE_TQUARKS);
    const P4Atom a = runTest(testProg(BP_FUNC_TQUARKS), BP_TYPE_TQUARKS, e);
    check(getBits(a, 0u, 8u) == 6u && getBits(a, 8u, 8u) == 2u,
          "quarks: methods on a member quark, a constant, its own calls");
    check(getBits(a, 16u, 8u) == 9u && getBits(a, 24u, 8u) == 3u,
          "quarks: a quark calling its members' methods; a quark param");
    check(getBits(a, 32u, 8u) == 138u,
          "quarks: overloads; Unsigned(8) & params in a quark and not");
    check(getBits(a, 40u, 1u) == 1u, "quarks: a Bool & parameter");
    check(getBits(a, 41u, 32u) == 0xff112233u, "quarks: an ARGB & parameter");
    const P4Atom & o = e.mW[1];
    check(getBits(o, 0u, 8u) == 6u && getBits(o, 8u, 8u) == 2u &&
          getBits(o, 16u, 8u) == 3u && getBits(o, 24u, 8u) == 1u,
          "quarks: methods and a quark param on another atom");
    check(getBits(o, 32u, 8u) == 138u, "quarks: Self & parameters");
  }
  {
    // references, slice 4 (2026-12-10): local quarks, refs to locals,
    // reference return types
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TLOCALREFS),
                             BP_TYPE_TLOCALREFS, e);
    check(getBits(a, 0u, 8u) == 6u && getBits(a, 8u, 8u) == 250u,
          "locals: a local quark, its method, a ref to it, copied out");
    check(getBits(a, 16u, 8u) == 26u,
          "locals: a scalar local by reference; a returned scalar ref");
    check(getBits(a, 24u, 8u) == 35u,
          "locals: reading through returned references");
    check(getBits(a, 32u, 8u) == 7u && getBits(a, 40u, 8u) == 9u,
          "locals: a ref returned into a local; one into self");
    // its getColor writes self (Liv 2026-12-11): the host's copy, so
    // the same color every call (k 26 + 10, pair swapped: lo 250, hi 6)
    Machine vm{};
    u32 c1 = 0u;
    u32 c2 = 0u;
    check(runColor(vm, g_tests, a, 0u, c1) &&
          runColor(vm, g_tests, a, 0u, c2) && c1 == 0xff24fa06u &&
          c2 == c1, "locals: a getColor that writes self, twice");
  }
  {
    // Int slice 1 (2026-12-11): Int(n) members, locals, parameters,
    // returns, saturating; signed wins; a narrow Int local by reference
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TINTS), BP_TYPE_TINTS, e);
    auto sget = [&](u32 pos, u32 len) {
      return (s32) signExtend(getBits(a, pos, len), len);
    };
    check(sget(0u, 4u) == 5 && sget(4u, 4u) == -7,
          "ints: a quark's Int(4)s, unary minus, saturation, a constant");
    check(sget(8u, 6u) == -31, "ints: Int * Int saturates into Int(6); ++");
    check(getBits(a, 14u, 4u) == 9u, "ints: unary minus, signed compare");
    check(sget(18u, 8u) == -104, "ints: an Int return, signed -");
    check(sget(26u, 8u) == 127, "ints: an Int(8) return saturates");
    check(getBits(a, 34u, 1u) == 1u,
          "ints: Int < Unsigned(32) is signed, the Unsigned saturated");
    check(sget(35u, 6u) == -2, "ints: an Int(6) local written by reference");
    // Int slice 2: value casts, saturating
    check(getBits(a, 41u, 4u) == 0u, "ints: (Unsigned(4)) of -3 is 0");
    check(sget(45u, 4u) == 7, "ints: (Int(4)) of 0xffffffff is 7");
    check(getBits(a, 49u, 8u) == 255u,
          "ints: (Unsigned(8)) of 291 is 255; (Int) of an Unsigned");
    check(sget(57u, 2u) == 1, "ints: (Int(2)) of a Bool");
  }
  for (int has = 0; has < 2; ++has) {
    // the checked cast faults on the wrong type; so does an access
    // after the atom changed type (getm's promise, kept per access)
    Env e(1u, 0);
    fillWindow(e, 1u);
    e.mW[0] = P4Atom::makeAtom(BP_TYPE_TCASTFAIL);
    e.mW[1] = P4Atom::makeAtom(has ? BP_TYPE_TREFS : BP_TYPE_TCASTS);
    u32 f = 0u;
    BytePhys::Machine vm{};
    try {
      vm.run(testProg(BP_FUNC_TCASTFAIL), e, 10'000u);
    } catch (const ::Fault & x) {
      f = x.code;
    }
    check(f == BF_TYPE && getBits(e.mW[0], 0u, 4u) == (u32) has,
          has ? "casts: an access after the atom changed faults"
              : "casts: a cast to the wrong type faults");
  }
  {
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TFALLBACK), BP_TYPE_TFALLBACK, e);
    check(getBits(a, 0u, 16u) == 6u, "fallback: body assigns the counter");
    check(getBits(a, 16u, 16u) == 25u, "fallback: counter read too deep");
    check(getBits(a, 32u, 16u) == 12u, "fallback: outer counter, inner loop");
    check(getBits(a, 48u, 16u) == 107u,
          "fallback: return from stack-counter loops");
  }
  {
    // *= /= %= on locals, members, array elements, a for step (2026-12-08)
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TCOMPOUND), BP_TYPE_TCOMPOUND, e);
    check(getBits(a, 0u, 16u) == 115u, "compound: *= /= %= on a local");
    check(getBits(a, 16u, 16u) == 428u, "compound: *= /= %= on a member");
    check(getBits(a, 32u, 8u) == 253u, "compound: on array elements");
    check(getBits(a, 40u, 4u) == 15u, "compound: a narrow member clamps");
    check(getBits(a, 44u, 16u) == 1093u, "compound: k *= 3 as a for step");
    check(e.mDraws.empty(), "compound: no random draws");
  }
  {
    // = and op= as values (2026-12-15): what the target then holds,
    // right to left chains, left to right operands
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TASSIGNX), BP_TYPE_TASSIGNX, e);
    check(getBits(a, 0u, 8u) == 56u, "assignx: (x = 5) + 1");
    check(getBits(a, 8u, 8u) == 14u, "assignx: a = b = 7");
    check(getBits(a, 16u, 8u) == 96u, "assignx: (sum += w) twice, in order");
    check(getBits(a, 24u, 4u) == 15u && getBits(a, 28u, 4u) == 15u,
          "assignx: the value is the clamped member");
    check(getBits(a, 32u, 8u) == 255u, "assignx: an array element's value");
    check(getBits(a, 40u, 8u) == 125u, "assignx: (mq = 50) + (mq += 25)");
    check(getBits(a, 48u, 8u) == 9u, "assignx: oddsOf(w, sum += w)");
    check(e.mDraws.size() == 1u, "assignx: exactly one random draw");
  }
  {
    // Atom & (2026-12-15, S0): a site, fixed at the binding
    Env e(1u, 0);
    fillWindow(e, 1u);
    e.mW[2] = P4Atom::makeAtom(BP_TYPE_TLOOPS);
    e.mW[2].mStg[1] = 0x12345678u;
    e.mW[8] = P4Atom::makeAtom(BP_TYPE_TATOMREF);
    const P4Atom two = e.mW[2];
    const P4Atom a = runTest(testProg(BP_FUNC_TATOMREF), BP_TYPE_TATOMREF, e);
    check(getBits(a, 0u, 8u) == 31u, "atomref: is, cast, isAccessible");
    check(getBits(e.mW[8], 8u, 8u) == 42u, "atomref: (T &) a writes ew[8]");
    check(memcmp(&e.mW[5], &two, sizeof two) == 0, "atomref: ew[5] = a");
    check(memcmp(&e.mW[3], &two, sizeof two) == 0, "atomref: b = a");
    check(e.mW[6].getType() == BP_TYPE_TATOMREF, "atomref: c = self");
    check(e.mW[7].isEmpty(), "atomref: d = Empty.instanceof");
    check(e.mW[4].getType() == BP_TYPE_TATOMREF,
          "atomref: f = Self.instanceof");
    check(e.mDraws.empty(), "atomref: no random draws");
  }
  {
    // ulam's ColorUtils, built in (2026-12-08): a local in behave, a
    // member in getColor; values worked by hand from ColorUtils.ulam
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a =
        runTest(testProg(BP_FUNC_TCOLORUTILS), BP_TYPE_TCOLORUTILS, e);
    check(getBits(a, 0u, 32u) == 0xff070e15u,
          "ColorUtils: dimmer(color(10, 20, 30)) in behave");
    check(e.mDraws.empty(), "ColorUtils: no random draws");
    static const u32 want[] = {0x80102030u, 0xff2c0102u, 0x403f00bfu,
                               0xff336699u, 0xff99b2ccu, 0xff489104u,
                               0xff030303u, 0xffffff04u, 0xffb24602u,
                               0xff070e15u};
    static const char * const what[] = {
        "ColorUtils: color(hex)", "ColorUtils: color(r, g, b), low bits",
        "ColorUtils: between, alpha the first's",
        "ColorUtils: between clamps the percent", "ColorUtils: modify",
        "ColorUtils: brighter", "ColorUtils: brighter(black)",
        "ColorUtils: brighter saturates", "ColorUtils: dimmer",
        "ColorUtils: behave's result through getColor"};
    Machine vm{};
    for (u32 s = 0u; s < 10u; ++s) {
      u32 argb = 0u;
      u32 why = 0u;
      const bool ok = runColor(vm, g_tests, a, s, argb, &why);
      if (!(ok && argb == want[s]))
        printf("  getColor(%u) = 0x%08x, want 0x%08x\n", s, argb, want[s]);
      check(ok && argb == want[s], what[s]);
    }
  }
  for (int mode = 1; mode <= 2; ++mode) {
    // random.oddsOf(a, b): create(b) < a, arguments left to right
    Env e(1u, mode);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TODDS), BP_TYPE_TODDS, e);
    check(getBits(a, 0u, 8u) == (mode == 1 ? 3u : 2u),
          mode == 1 ? "oddsOf: lowest draws" : "oddsOf: highest draws, "
          "arguments left to right");
    check(e.mDraws.size() == 3u, "oddsOf: one draw each");
  }
  {
    // arrays, typedef, ARGB; getColor called by behave and by the host
    Env e(1u, 0);
    fillWindow(e, 1u);
    const P4Atom a = runTest(testProg(BP_FUNC_TARRAYS), BP_TYPE_TARRAYS, e);
    check(getBits(a, 0u, 16u) == 442u, "arrays: getel/setel on locals");
    check(getBits(a, 16u, 24u) == 0x204060u, "arrays: hue");
    check(getBits(a, 40u, 8u) == 0x91u, "arrays: Bool[8] member");
    check(getBits(a, 48u, 16u) == 0x123fu,
          "arrays: Unsigned(4)[4] member, saturating element");
    check(e.mDraws.empty(), "arrays: no random draws");
    Machine vm{};
    u32 argb = 0u;
    u32 why = 0u;
    const bool r0 = runColor(vm, g_tests, a, 0u, argb, &why);
    check(r0 && argb == 0xff204060u, "getColor(0): 0xff000000 + hue");
    const bool r1 = runColor(vm, g_tests, a, 1u, argb, &why);
    check(r1 && argb == 0xffffffffu, "getColor(1): gray, saturated");
    const bool r5 = runColor(vm, g_tests, a, 5u, argb, &why);
    check(r5 && argb == 0xff150505u, "getColor(5): colors(5)");
    const bool r3 = runColor(vm, g_tests, a, 3u, argb, &why);
    check(r3 && argb == 0xff808080u, "getColor(3): super, the color=");
    const bool r4 = runColor(vm, g_tests, a, 4u, argb, &why);
    check(r4 && argb == 0xff38506bu, "getColor(4): a blend by * / %");
    check(colorFor(g_tests, BP_TYPE_TLOOPS) == NO_FUNC &&
          !runColor(vm, g_tests, e.mW[3], 0u, argb, &why) && why == 0u,
          "no getColor: runColor says no, no fault");
    P4Atom wrong = P4Atom::makeAtom(BP_TYPE_TARRAYS);
    check(runColor(vm, g_tests, wrong, 0u, argb, &why) &&
          argb == 0xff000000u, "getColor of a fresh atom");
  }
  {
    // the host's HostColors: getColor through the shared table, the
    // counters, a new selector, the appendix color for a type without
    // getColor (2026-12-08)
    HostColors & hc = HostColors::get();
    std::vector<u32> words((sizeof(Tests::BP_BCP) + 3u) / 4u);
    memcpy(words.data(), Tests::BP_BCP, sizeof(Tests::BP_BCP));
    hc.setSelector(0u);
    hc.load(words, "type " + std::to_string(BP_TYPE_TLOOPS) +
            " name=TLoops color=0x123456\n");
    P4Atom g = P4Atom::makeAtom(BP_TYPE_TARRAYS);
    setBits(g, 16u, 24u, 0x204060u);              // hue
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
      setBits(k, 16u, 24u, hue);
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
    P4Atom l = P4Atom::makeAtom(BP_TYPE_TLOOPS);
    check(hc.colorOf(l, argb) && argb == 0xff123456u,
          "HostColors: the appendix color without getColor");
    P4Atom m = P4Atom::makeAtom(BP_TYPE_TMETHODS);
    check(!hc.colorOf(m, argb), "HostColors: no color at all");
    check(hc.describe().find("cache hits 14.3%, runs 6 (cold 5, "
                             "collision 1, raced 0)") != std::string::npos,
          "HostColors: describe() shows the hit rate and the misses");
    hc.clear();
    check(!hc.colorOf(g, argb), "HostColors: cleared, nothing");
  }
  printf("compiler: test programs (methods, loops, locals, window, "
         "incdec, refs, compound, ColorUtils, fallback, arrays) give "
         "their expected results\n");
}

/* The microbenchmark programs, as the EWP's runBench runs them: Bench
   atom at the center, BP_FUEL 10,000. */
void testBench() {
  using BytePhys::Machine;
  namespace BB = BytePhys::Bench;
  const u32 per = 50u * 8u;             // benchgen PASSES * COPIES
  u32 base = 0u;
  printf("bench insns:");
  for (u32 i = 0; i < BB::BP_PROG_COUNT; ++i) {
    Env e(7u + i, 0);
    fillWindow(e, i);
    e.mW[0] = P4Atom::makeAtom(BB::BP_TYPE_BENCH);
    e.mW[0].mData0 = (u16) (1234u + i);
    const Env before = e;
    Machine vm{};
    try {
      check(vm.run(benchProg(BB::BP_PROG_FUNCS[i]), e, 10'000u), "bench commits");
    } catch (const Fault & f) {
      printf("\nFAIL: bench %s faulted %u\n", BB::BP_PROG_NAMES[i], f.code);
      ++g_bad;
      continue;
    }
    printf(" %s %u", BB::BP_PROG_NAMES[i] + 4, vm.mExecuted);
    check(memcmp(&e.mW[1], &before.mW[1],
                 sizeof(P4Atom) * (BytePhys::SITES - 1u)) == 0,
          "bench leaves the neighbors alone");
    check(e.mW[0].getType() == BB::BP_TYPE_BENCH &&
          e.mW[0].mData0 == before.mW[0].mData0,
          "bench keeps the center's type and idx");
    if (i == 0u) base = vm.mExecuted;
    else check(vm.mExecuted > base && (vm.mExecuted - base) % per == 0u,
               "bench runs base + whole pattern copies");
  }
  printf("\n");
}

/* ByteCache.h: code run through the chunk cache behaves exactly as in
   place, for the physics (FB1 calls kabam: a second chunk) and for a
   function split across chunks (the test physics); the slot hint, scans
   (two chunks sharing a hint), FIFO eviction, rebinding to another
   image, and refreshOne (which also repairs a corrupted copy) behave
   and count right.  And the dispatch mask: an opcode byte
   past OP_COUNT faults BF_OPCODE (unverified code, as only corruption
   could make it). */
void testCodeCache() {
  using BytePhys::Program;
  using BytePhys::BCPView;
  using BytePhys::CodeCache;
  using BytePhys::BP_TYPE_BFB1;
  using BytePhys::BP_TYPE_BFB4;
  using BytePhys::OP_COUNT;
  using BytePhys::OP_HALT1;
  using BytePhys::BF_OPCODE;
  BytePhys::Machine vm{};
  CodeCache<12> cache{};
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
      try {
        ra = vm.run(*progs[fb], a, 10'000u);
        rb = vm.run(*progs[fb], b, 10'000u, cache);
      } catch (const Fault &) {
        check(false, "cache: a program faulted");
        continue;
      }
      check(ra == rb && sameWindow(a, b) && a.mDraws == b.mDraws,
            "cache: cached run differs from in place");
    }
  }
  const BCPView & img = g_phys;
  check(cache.mMisses <= img.mChunkCount && cache.mMisses >= 2u,
        "cache: each chunk misses once, then hits");
  // the test physics has a function longer than a chunk: run every
  // test program through a 2-slot cache (evictions mid-call) and in place
  {
    namespace T = BytePhys::Tests;
    CodeCache<2> two{};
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
              "cache: a 2-slot cache changes a test program's run");
      }
    }
    check(two.mMisses > 2u, "cache: the 2-slot cache evicted");
  }
  // hint, scan and FIFO: chunks through two slots (BP_IMAGE has 3)
  check(img.mChunkCount >= 3u, "cache: the physics has 3 chunks");
  CodeCache<2> ff{};
  ff.reset();
  ff.bind(img);
  const u8 * p0 = ff.chunk(0);
  const u8 * p1 = ff.chunk(1);
  check(ff.mMisses == 2u && ff.mScans == 0u && p0 != p1,
        "fifo: two misses fill two slots");
  check(memcmp(p1, img.mCode + img.mChunkStart[1],
               BytePhys::chunkLength(img, 1)) == 0,
        "fifo: the slot holds the chunk's bytes");
  check(ff.chunk(0) == p0 && ff.chunk(1) == p1 && ff.mMisses == 2u &&
        ff.mScans == 0u, "hint: hits by hint, nothing counted");
  ff.chunk(2);                          // evicts chunk 0 (first in)
  check(ff.mMisses == 3u && ff.chunk(1) == p1 && ff.mMisses == 3u,
        "fifo: the second one stayed");
  ff.chunk(0);
  check(ff.mMisses == 4u, "fifo: the first one in was evicted");
  ff.bind(img);
  check(ff.mMisses == 4u && ff.chunk(0) != nullptr && ff.mMisses == 4u,
        "bind: the same image keeps the slots");
  // two chunks sharing a hint entry: a 1-entry hint table
  CodeCache<2, BytePhys::CHUNK_MAX, 1> sh{};
  sh.reset();
  sh.bind(img);
  const u8 * s0 = sh.chunk(0);
  const u8 * s1 = sh.chunk(1);          // overwrites the hint
  check(sh.chunk(0) == s0 && sh.mScans == 1u && sh.mMisses == 2u,
        "hint: a shared entry falls back to a scan hit");
  check(sh.chunk(0) == s0 && sh.mScans == 1u,
        "hint: the scan rewrote the hint");
  check(sh.chunk(1) == s1 && sh.mScans == 2u, "hint: and back");
  // rebinding to another image empties the cache
  {
    namespace T = BytePhys::Tests;
    ff.bind(g_tests);
    const u32 m = ff.mMisses;
    const u8 * t0 = ff.chunk(0);
    check(ff.mMisses == m + 1u &&
          memcmp(t0, g_tests.mCode, g_tests.mChunkStart[1]) == 0,
          "bind: another image empties the cache");
  }
  // refreshOne: round robin, repairs a corrupted copy, skips empties
  CodeCache<2> rf{};
  rf.reset();
  rf.refreshOne();                      // slot 0 (the turn advances)
  check(rf.mRefreshes == 0u, "refresh: nothing bound, nothing done");
  rf.bind(img);
  u8 * q = const_cast<u8 *>(rf.chunk(2));
  q[0] ^= 0x40u;                        // a flipped bit
  rf.refreshOne();                      // slot 1: empty, skipped
  rf.refreshOne();                      // slot 0: chunk 2
  check(rf.mRefreshes == 1u &&
        memcmp(q, img.mCode + img.mChunkStart[2],
               BytePhys::chunkLength(img, 2)) == 0,
        "refresh: restores a corrupted copy, skips an empty slot");
  rf.refreshOne();                      // slot 1 again: still empty
  rf.refreshOne();                      // slot 0 again
  check(rf.mRefreshes == 2u, "refresh: round robin back to slot 0");
  // the dispatch mask: bytes at or past OP_COUNT cannot jump wild
  auto runRaw = [&](std::vector<u8> code) -> u32 {
    Env e(1u, 0);
    fillWindow(e, 1u, 4u);
    RawImage ri(code, nullptr);       // fails verifyBCP: run it anyway,
    BytePhys::viewBCP((const u8 *) ri.blob.data(), ri.img);  // as only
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
  constexpr u32 SLOTS = BytePhys::Machine::OPS_SLOTS;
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
  check(runRaw({(u8) (above | BytePhys::OP_HALT0)}) == 0u,
        "mask: the top bits set still run halt0");
  // EXT masks k to EXT_SLOTS the same way (Int slice 1): past X_COUNT
  // faults, a byte above the mask runs the op it masks to
  {
    using namespace BytePhys;
    const u8 P8 = OP_PUSH8;
    check(runRaw({P8, 1, P8, 2, OP_EXT, (u8) X_COUNT, OP_HALT1}) ==
          BF_OPCODE, "ext mask: k past X_COUNT faults BF_OPCODE");
    check(runRaw({P8, 1, P8, 2, OP_EXT, (u8) (EXT_SLOTS - 1u), OP_HALT1})
          == BF_OPCODE, "ext mask: the last slot faults BF_OPCODE");
    check(runRaw({P8, 1, P8, 2, OP_EXT, (u8) (0xf8u | X_SADD), OP_HALT1})
          == 0u, "ext mask: a byte above the mask runs the masked op");
  }
  printf("code cache: %u scans, %u misses, %u bytes copied; "
         "cache<12> %zu bytes\n",
         (unsigned) cache.mScans, (unsigned) cache.mMisses,
         (unsigned) cache.mBytesCopied, sizeof(cache));
}

/* BCP blobs (BytePhys.h 'BCP'): bcpasm.py and packBCP pack the same
   bytes; verifyBCP / openBCP refuse every kind of damage to the blob
   itself, and a flipped code byte under a fixed checksum still fails. */
void testBCP() {
  using namespace BytePhys;
  // repack the physics from its opened view: identical to bcpasm's blob
  {
    std::vector<std::vector<u8>> chunks;
    for (u32 c = 0; c < g_phys.mChunkCount; ++c)
      chunks.emplace_back(g_phys.mCode + g_phys.mChunkStart[c],
                          g_phys.mCode + g_phys.mChunkStart[c + 1u]);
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
                                       g_phys.mFirstType, tf, sy, cf);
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
  check(damaged(BCPH_RESERVED, 1u, true) == BCP_BAD_TABLE,
        "bcp: reserved words");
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

/* Atom symbols (BytePhys.h 'SYMBOLS'): xulam's @symbol(..) reaches the
   blob's table; types without one have none; lookups both ways; bad or
   repeated slots are refused. */
void testSymbols() {
  using namespace BytePhys;
  static_assert(symbolWord("DR") == DReg::BP_SYMBOL_DREG, "DR");
  static_assert(symbolWord("_l9") == Tests::BP_SYMBOL_TLOOPS, "_l9");
  static_assert(symbolWord("") == NO_SYMBOL &&
                symbolWord("ABCD") == NO_SYMBOL &&
                symbolWord("9a") == NO_SYMBOL &&
                symbolWord("a-") == NO_SYMBOL &&
                symbolWord("x") == (u32) 'x', "symbolWord rules");
  static_assert(symbolSlotOk(0u) && symbolSlotOk(symbolWord("Re")) &&
                !symbolSlotOk(0x00520044u) &&       // "D\0R": a hole
                !symbolSlotOk(0x44434241u) &&       // 4 chars
                !symbolSlotOk((u32) '9'), "symbolSlotOk");
  check(typeOfSymbol(g_dreg, symbolWord("DR")) == DReg::BP_TYPE_DREG &&
        typeOfSymbol(g_dreg, symbolWord("Re")) == DReg::BP_TYPE_RES &&
        typeOfSymbol(g_dreg, symbolWord("re")) == NO_TYPE &&
        typeOfSymbol(g_dreg, NO_SYMBOL) == NO_TYPE,
        "symbols: typeOfSymbol in dreg (case matters)");
  check(symbolOf(g_tests, Tests::BP_TYPE_TWINDOW) == symbolWord("TW") &&
        symbolOf(g_tests, Tests::BP_TYPE_TLOOPS) == symbolWord("_l9") &&
        symbolOf(g_tests, Tests::BP_TYPE_TLOCALS) == NO_SYMBOL &&
        symbolOf(g_tests, 3u) == NO_SYMBOL &&
        symbolOf(g_phys, BP_TYPE_BFB1) == symbolWord("BF1"),
        "symbols: symbolOf, and unsymboled types");
  // repack dreg with its symbols: identical to bcpasm's blob
  {
    const BCPView & d = g_dreg;
    std::vector<std::vector<u8>> chunks;
    for (u32 c = 0; c < d.mChunkCount; ++c)
      chunks.emplace_back(d.mCode + d.mChunkStart[c],
                          d.mCode + d.mChunkStart[c + 1u]);
    std::vector<u16> fch(d.mFuncChunk, d.mFuncChunk + d.mFuncCount);
    std::vector<u16> tf(d.mTypeFunc, d.mTypeFunc + d.mTypeCount);
    std::vector<u32> sy(d.mSymbols, d.mSymbols + d.mTypeCount);
    std::vector<u16> cf(d.mColorFunc, d.mColorFunc + d.mTypeCount);
    const std::vector<u32> w = packBCP(chunks, fch, &d.mLayout,
                                       d.mFirstType, tf, sy, cf);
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
  namespace D = BytePhys::DReg;
  BytePhys::Machine vm{};
  const BytePhys::Program progs[2] = {{&g_dreg, D::BP_FUNC_DREG},
                                      {&g_dreg, D::BP_FUNC_RES}};
  const u16 kinds[6] = {0u, 0u, D::BP_TYPE_DREG, D::BP_TYPE_RES, 4u,
                        P4Atom::INACCESSIBLE_TYPE};
  long runs = 0;
  u32 news = 0;
  for (int mode = 0; mode < 3; ++mode) {
    for (u32 seed = 1; seed <= 4000; ++seed) {
      for (int k = 0; k < 2; ++k) {
        Env n(seed * 104729u + (u32) mode, mode);
        Env b(seed * 104729u + (u32) mode, mode);
        u32 s = seed * 2654435761u + 7u;
        for (u32 i = 0; i < BytePhys::SITES; ++i) {
          s ^= s << 13;
          s ^= s >> 17;
          s ^= s << 5;
          n.mW[i] = P4Atom::makeAtom(kinds[s % 6u]);
          // state on the others; an empty atom is the clean one (a
          // native swap moves the empty atom, bytecode makes a new one)
          if (kinds[s % 6u] != 0u) n.mW[i].mStg[0] = s;
        }
        n.mW[0] = P4Atom::makeAtom(k == 0 ? D::BP_TYPE_DREG
                                          : D::BP_TYPE_RES);
        n.mW[0].mStg[1] = seed;
        memcpy(b.mW, n.mW, sizeof(n.mW));
        u32 resBefore = 0;
        for (u32 i = 1; i <= 4u; ++i)
          resBefore += n.mW[i].getType() == D::BP_TYPE_RES;
        const bool rn = k == 0 ? nativeDReg(n, D::BP_TYPE_DREG,
                                            D::BP_TYPE_RES)
                               : nativeRes(n);
        bool rb = false;
        try {
          rb = vm.run(progs[k], b, 10'000u);
        } catch (const Fault &) {
          check(false, "bytecode DReg/Res faulted");
          continue;
        }
        check(rn == rb, "DReg/Res: results differ");
        check(sameWindow(n, b), k == 0 ? "DReg windows differ"
                                       : "Res windows differ");
        check(n.mDraws == b.mDraws, "DReg/Res: draws differ");
        u32 resAfter = 0;
        for (u32 i = 1; i <= 4u; ++i)
          resAfter += b.mW[i].getType() == D::BP_TYPE_RES;
        news += k == 0 && resAfter > resBefore;
        ++runs;
      }
    }
  }
  check(news > 0u, "DReg: never made a Res (OP_NEW untested)");
  // OP_NEW: the type is checked once, by verify; the site at run time
  using namespace BytePhys;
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
  using namespace BytePhys;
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
  check(top({OP_FIT}, {1u}) == (0xdead0000u | BF_PC),
        "ints: verify: truncated fit");
  check(refFault({P8, 4, OP_GETR, (u8) (SG | 80u), 1, OP_HALT1}) == BF_REF,
        "ints: verify: a signed off over 79");
  printf("ints: ext's signed ops, fit, signed fields\n");
}

void testArrays() {
  using namespace BytePhys;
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
    } catch (const ::Fault & f) {       // (not BytePhys::Fault)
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
             u32 type = BytePhys::Mix::BP_TYPE_MIXER) {
  P4Atom a = P4Atom::makeAtom(type);
  a.mStg[0] = r | g << 8 | b << 16;
  return a;
}

/* MixerU, Mixer's A/B twin with the Unsigned color step: the same
   answers as Mixer's, at both ends of the step's clamp. */
void testMixU() {
  using namespace BytePhys;
  const u32 types[2] = {Mix::BP_TYPE_MIXER, Mix::BP_TYPE_MIXERU};
  const u16 funcs[2] = {Mix::BP_FUNC_MIXER, Mix::BP_FUNC_MIXERU};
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
  using namespace BytePhys;
  const Program p = {&g_mix, Mix::BP_FUNC_MIXER};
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
    check(e.mW[1].getType() == Mix::BP_TYPE_MIXER &&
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
      check(t == Mix::BP_TYPE_MIXER || t == 0u,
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
  testBits();
  testCompiler();
  testBench();
  testCodeCache();
  if (g_bad) {
    printf("bytephys_test: %d FAILED\n", g_bad);
    return 1;
  }
  printf("bytephys_test: all checks passed\n");
  return 0;
}
