#pragma once

#include <cstdint>

// Private, little-endian records in optional simulation-only VFS archives.
// These IDs are distinct from the OGF vertex formats and from the OggS magic.
// A new layout needs a new tag. The original installation is never rewritten.
namespace xrr_simulation::media
{
constexpr uint32_t first_vertex_type = 0x31483350; // version 1, plus the link count
constexpr uint32_t vertex_size[] = {0, 16, 20, 26, 32};
constexpr uint32_t wave_type = 0x31573353; // S3W1

#pragma pack(push, 1)
struct Wave
{
    uint32_t tag;
    uint32_t channels;
    int64_t samples;
    uint32_t comment_bytes;
    uint8_t comment[24];

    static uint32_t used_bytes(uint32_t version)
    {
        switch (version)
        {
        case 1: return 16;
        case 2: return 20;
        case 3: return 24;
        default: return 4; // only the unknown version is read
        }
    }
};
#pragma pack(pop)
static_assert(sizeof(Wave) == 44);
}
