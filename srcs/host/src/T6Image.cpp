// SPDX-License-Identifier: GPL-3.0-or-later
#include "T6Image.h"
#include "HostBlock.h"
#include <fstream>
#include "Fail.h"
#include "xulam/vm.h"
#include "HostColors.h"
#include <cstring>
#include <iterator>

namespace MFM {

  static_assert(T6Image::EWP_ARENA_BYTES ==
                (u32) xulam::vm::Machine::ARENA_BYTES,
                "T6Image's room for the EWP's arena is the VM's arena");
  void T6Image::init(std::string ikey, u8 imageCode, std::string path) {
    mIKey = ikey;
    mBinFilePath = path;
    mImageCode = imageCode;
    loadBinFile();
    MFM_API_ASSERT(mImageCode==getImageCode(),BAD_VALUE);
  }

  std::string T6Image::to_repr() const {
    char buf[1024];
    snprintf(buf,sizeof(buf),"<T6Image:%s.%u,len=%u,ibh=0x%08x>",
             mIKey.c_str(),
             getImageCode(),
             getBinFileSize(),
             getBinFileWords()[WORD_OF_PTR_TO_IMAGE_BLOCK_HEADER]);
    return std::string(buf);
  }

  void T6Image::loadBinFile() {
    std::ifstream file(mBinFilePath, std::ios::binary | std::ios::ate); // Open in binary mode and at end

    if (!file.is_open()) 
      HOST_FATAL(NOT_FOUND,"Failed to open file: %s", mBinFilePath.c_str());

    mBinFileSize = file.tellg(); 
    mHostBlockAddr = mBinFileSize - sizeof(HostBlock);

    file.seekg(0, std::ios::beg); // Seek back to beginning

    mTheBinFile = std::make_unique<char[]>(mBinFileSize);

    if (!file.read(mTheBinFile.get(), mBinFileSize))
      HOST_FATAL(READ_FAILURE,"Failed to read file: %s", mBinFilePath.c_str());

    file.close();
  }

  /* Read a BCP file, verify it exactly as the EWP will (verifyBCP:
     header, checksum, tables, every instruction), check that it fits
     between the end of the image and physicsLimit(), and keep it for
     CodeManager::deployRISCVCodeFromImage to write after the image.
     The file's appendix (past the header's size; xulam/vm.h 'APPENDIX')
     stays on the host. */
  std::string T6Image::attachPhysics(std::string path) {
    std::ifstream file(path, std::ios::binary);
    if (!file.is_open()) return "cannot open " + path;
    std::vector<char> bytes((std::istreambuf_iterator<char>(file)),
                            std::istreambuf_iterator<char>());
    u32 size = (u32) bytes.size();
    if (size >= xulam::vm::BCP_HEADER_BYTES) {
      const u32 blob = xulam::vm::bcpRd32((const u8 *) bytes.data(),
                                         xulam::vm::BCPH_SIZE);
      if (blob >= xulam::vm::BCP_HEADER_BYTES && blob < size)
        size = blob;                    // strip the appendix
    }
    char buf[256];
    if (size == 0u || size % 4u != 0u) {
      snprintf(buf, sizeof(buf), "%s: %u bytes, not a whole number of "
               "words", path.c_str(), size);
      return buf;
    }
    std::vector<u32> words(size / 4u);
    memcpy(words.data(), bytes.data(), size);
    const u8 * b = (const u8 *) words.data();
    const u32 bad = xulam::vm::verifyBCP(b, size);
    if (bad != 0u) {
      snprintf(buf, sizeof(buf), "%s: verifyBCP refuses it (0x%x, "
               "xulam/vm.h 'BCP')", path.c_str(), bad);
      return buf;
    }
    const u32 at = physicsAddr();
    const u32 lim = physicsLimit();
    if (at > lim || size > lim - at) {
      snprintf(buf, sizeof(buf), "%s: %u bytes do not fit after image %s "
               "(0x%x..0x%x, room %u)", path.c_str(), size, mIKey.c_str(),
               at, lim, at < lim ? lim - at : 0u);
      return buf;
    }
    mPhysicsWords = words;
    mPhysicsPath = path;
    // the host draws with its colors (getColor, appendix color=)
    HostColors::get().load(words, std::string(bytes.begin() + size,
                                              bytes.end()));
    return "";
  }

  void T6Image::attachNoPhysics() {
    mPhysicsWords.assign(4u, 0u);
    mPhysicsPath = "";
    HostColors::get().clear();
  }

  std::string T6Image::describePhysics() const {
    char buf[512];
    const u32 at = physicsAddr();
    if (!takesPhysics())
      snprintf(buf, sizeof(buf), "%s: takes no physics", mIKey.c_str());
    else if (mPhysicsPath.size() == 0u)
      snprintf(buf, sizeof(buf), "%s: no physics loaded (empty marker at "
               "0x%x; the image's compiled-in one runs)", mIKey.c_str(), at);
    else {
      const u32 size = (u32) mPhysicsWords.size() * 4u;
      const u8 * b = (const u8 *) mPhysicsWords.data();
      snprintf(buf, sizeof(buf), "%s: physics %s, %u bytes, checksum "
               "0x%08x, %u types from %u, at 0x%x (room %u)",
               mIKey.c_str(), mPhysicsPath.c_str(), size,
               xulam::vm::bcpRd32(b, xulam::vm::BCPH_CHECKSUM),
               xulam::vm::bcpRd16(b, xulam::vm::BCPH_TYPES),
               xulam::vm::bcpRd16(b, xulam::vm::BCPH_FIRST_TYPE), at,
               physicsLimit() - at);
    }
    return buf;
  }
}
