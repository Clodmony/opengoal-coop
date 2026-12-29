// Co-op saves of older versions (saves/coop) are copied into the one save list (AI-assisted).
#include <cstring>

#include "common/util/FileUtil.h"

#include "game/kernel/common/kmemcard.h"
#include "gtest/gtest.h"

namespace {
constexpr int kHeader = 0x400;
constexpr int kBank = 0x10000;
constexpr int kPreviewMark = 12 + 15 * 4;
constexpr int kSaveMark = kHeader + 16 + 15 * 4;

u32 word(const std::vector<u8>& data, int offset) {
  u32 v;
  memcpy(&v, data.data() + offset, 4);
  return v;
}

// a bank of zeros with this checksum in both headers
std::vector<u8> make_bank(u32 checksum) {
  std::vector<u8> data(kBank + 2 * kHeader, 0);
  memcpy(data.data() + 4, &checksum, 4);
  memcpy(data.data() + kHeader + kBank + 4, &checksum, 4);
  return data;
}

// same sum as the game's
u32 checksum(const std::vector<u8>& bank) {
  u32 result = 0;
  for (int i = 0; i < kBank / 4; i++) {
    result = result << 1 ^ (s32)result >> 0x1f ^ word(bank, kHeader + i * 4) ^ 0x12345678;
  }
  return result ^ 0xedd1e666;
}
}  // namespace

class MemcardCoopSaves : public ::testing::Test {
 protected:
  void SetUp() override {
    root = fs::temp_directory_path() / "jak-coop-saves-test";
    fs::remove_all(root);
    file_util::override_user_config_dir(root, true);
    saves = file_util::get_user_memcard_dir(GameVersion::Jak1);
  }
  void TearDown() override {
    file_util::override_user_config_dir(fs::path(), false);
    fs::remove_all(root);
  }
  fs::path bank(const fs::path& dir, int n) {
    return dir / "BASCUS-97124AYBABTU!" / ("bank" + std::to_string(n) + ".bin");
  }
  void write(const fs::path& path, const std::vector<u8>& data) {
    file_util::create_dir_if_needed_for_file(path);
    file_util::write_binary_file(path, data.data(), data.size());
  }
  fs::path root, saves;
};

TEST_F(MemcardCoopSaves, CopiesOnceIntoEmptySlotsWithMark) {
  auto good = make_bank(0);
  good = make_bank(checksum(good));
  const auto broken = make_bank(1);
  const std::vector<u8> own(8, 7);
  write(bank(saves, 0), own);            // slot 1 is in use
  write(bank(saves / "coop", 0), good);  // co-op slot 1, both banks
  write(bank(saves / "coop", 1), good);
  write(bank(saves / "coop", 4), broken);  // co-op slot 3

  mc_copy_coop_saves(GameVersion::Jak1);
  EXPECT_EQ(file_util::read_binary_file(bank(saves, 0)), own);
  for (int n : {2, 3}) {
    const auto copy = file_util::read_binary_file(bank(saves, n));
    EXPECT_EQ(word(copy, kPreviewMark), 1);
    EXPECT_EQ(word(copy, kHeader + kBank + kPreviewMark), 1);
    EXPECT_EQ(word(copy, kSaveMark), 1);
    EXPECT_EQ(word(copy, 4), checksum(copy));
    EXPECT_EQ(word(copy, kHeader + kBank + 4), checksum(copy));
  }
  EXPECT_EQ(file_util::read_binary_file(bank(saves, 4)), broken);
  EXPECT_EQ(file_util::read_binary_file(bank(saves / "coop", 0)), good);

  mc_copy_coop_saves(GameVersion::Jak1);  // the next start copies nothing again
  EXPECT_FALSE(fs::exists(bank(saves, 6)));
}

TEST_F(MemcardCoopSaves, FullListIsLeftAlone) {
  const std::vector<u8> own(8, 7);
  for (int slot = 0; slot < 4; slot++) {
    write(bank(saves, slot * 2), own);
  }
  auto good = make_bank(0);
  write(bank(saves / "coop", 0), make_bank(checksum(good)));
  mc_copy_coop_saves(GameVersion::Jak1);
  for (int slot = 0; slot < 4; slot++) {
    EXPECT_EQ(file_util::read_binary_file(bank(saves, slot * 2)), own);
    EXPECT_FALSE(fs::exists(bank(saves, slot * 2 + 1)));
  }
  fs::remove(bank(saves, 6));  // a slot is free now
  mc_copy_coop_saves(GameVersion::Jak1);
  EXPECT_TRUE(fs::exists(bank(saves, 6)));
}
