// Optional offline helper for headless_pack.py. Build with the same Vorbis
// libraries as the game. Only the resulting QA archives enter the lab.
#include "../../src/xrGame/xrRazom/server/xrr_stored_media.h"
#include <vorbis/vorbisfile.h>
#include <cstdio>
#include <cstring>

using namespace xrr_simulation::media;

static uint32_t inspect_wave(void* source, ov_callbacks callbacks, Wave* output, uint32_t capacity)
{
    if (capacity < sizeof(Wave)) return 0;
    OggVorbis_File file = {};
    if (ov_open_callbacks(source, &file, nullptr, 0, callbacks) < 0) return 0;
    const auto* info = ov_info(&file, -1);
    const auto* text = ov_comment(&file, -1);
    const auto count = ov_pcm_total(&file, -1);
    // Keep unfamiliar streams intact. LoadWave requires a 44100 Hz source.
    bool valid = info && info->rate == 44100 && (info->channels == 1 || info->channels == 2) &&
                 count > 0 && ov_streams(&file) == 1 && text;
    if (valid)
    {
        *output = Wave{wave_type, uint32_t(info->channels), count};
        if (text->comments)
        {
            uint32_t version = 0;
            const int size = text->comment_lengths[0];
            if (size >= 4) memcpy(&version, text->user_comments[0], 4);
            output->comment_bytes = Wave::used_bytes(version);
            valid = size >= int(output->comment_bytes);
            if (valid) memcpy(output->comment, text->user_comments[0], output->comment_bytes);
        }
    }
    if (valid)
    {
        // Verify the exact inputs used by the game. A failure is fatal to the
        // packer, whereas an unsupported file is retained byte for byte.
        if (output->samples != count || int(output->channels) != info->channels ||
            bool(output->comment_bytes) != bool(text->comments) ||
            (output->comment_bytes && memcmp(output->comment, text->user_comments[0], output->comment_bytes)))
        {
            ov_clear(&file);
            return UINT32_MAX;
        }
    }
    ov_clear(&file);
    return valid ? sizeof(Wave) : 0;
}

extern "C" __declspec(dllexport) uint32_t s3_wave(const wchar_t* path, Wave* output, uint32_t capacity)
{
    FILE* source = nullptr;
    if (_wfopen_s(&source, path, L"rb")) return 0;
    const auto result = inspect_wave(source, OV_CALLBACKS_NOCLOSE, output, capacity);
    fclose(source);
    return result;
}

// Archive payloads stay in memory. Give Vorbis the same seekable input as
// the game's IReader without creating any temporary sound files.
struct MemoryFile
{
    const uint8_t* bytes;
    size_t size, offset;

    static size_t read(void* buffer, size_t width, size_t items, void* context)
    {
        auto& self = *static_cast<MemoryFile*>(context);
        if (!width) return 0;
        const auto available = (self.size - self.offset) / width;
        if (items > available) items = available;
        memcpy(buffer, self.bytes + self.offset, items * width);
        self.offset += items * width;
        return items;
    }

    static int seek(void* context, ogg_int64_t displacement, int origin)
    {
        auto& self = *static_cast<MemoryFile*>(context);
        int64_t base = 0;
        if (origin == SEEK_END) base = self.size;
        else if (origin == SEEK_CUR) base = self.offset;
        else if (origin != SEEK_SET) return -1;
        if (displacement < -base || displacement > int64_t(self.size) - base) return -1;
        self.offset = size_t(base + displacement);
        return 0;
    }

    static long tell(void* context) { return long(static_cast<MemoryFile*>(context)->offset); }
};

extern "C" __declspec(dllexport) uint32_t s3_wave_data(
    const uint8_t* bytes, uint32_t length, Wave* output, uint32_t capacity)
{
    if (!length || length > INT32_MAX) return 0;
    MemoryFile data{bytes, length, 0};
    return inspect_wave(&data, {MemoryFile::read, MemoryFile::seek, nullptr, MemoryFile::tell}, output, capacity);
}

static uint32_t links(uint32_t type)
{
    // xrEngine/Fmesh.h and the legacy aliases accepted by CSkeletonX.
    switch (type)
    {
    case 1: case 1 * 0x12071980: return 1;
    case 2: case 2 * 0x12071980: return 2;
    case 3: case 4 * 0x12071980: return 3;
    case 4: case 5 * 0x12071980: return 4;
    default: return 0;
    }
}

extern "C" __declspec(dllexport) uint32_t s3_vertices(
    const uint8_t* source, uint32_t bytes, uint8_t* target, uint32_t capacity)
{
    if (bytes < 8) return 0;
    uint32_t type, count;
    memcpy(&type, source, 4);
    memcpy(&count, source + 4, 4);
    const uint32_t n = links(type);
    if (!n || !count) return 0;
    const auto width = vertex_size[n];
    const auto stride = width + 44;
    if (uint64_t(count) * stride + 8 != bytes || uint64_t(count) * width + 8 > capacity) return 0;

    // xrEngine/bone.h uses 2-byte packing. Copy the original bytes, including
    // all stored influences. No normalization or floating point conversion.
    const uint32_t stored = first_vertex_type + n;
    memcpy(target, &stored, 4);
    memcpy(target + 4, &count, 4);
    source += 8;
    target += 8;
    for (uint32_t i = 0; i < count; ++i, source += stride, target += width)
    {
        if (n == 1)
        {
            memcpy(target, source, 12);
            memcpy(target + 12, source + 56, 4);
        }
        else
        {
            memcpy(target, source + 2 * n, 12);
            memcpy(target + 12, source, 2 * n);
            memcpy(target + 12 + 2 * n, source + 2 * n + 48, 4 * (n - 1));
        }
        // Independent source offsets from the four declarations in bone.h.
        // Compare all kept fields even for models never spawned on a QA map.
        static constexpr uint32_t position[] = {0, 0, 4, 6, 8};
        static constexpr uint32_t bone[] = {0, 56, 0, 0, 0};
        static constexpr uint32_t weight[] = {0, 0, 52, 54, 56};
        if (memcmp(target, source + position[n], 12) ||
            memcmp(target + 12, source + bone[n], n == 1 ? 4 : 2 * n) ||
            (n > 1 && memcmp(target + width - 4 * (n - 1), source + weight[n], 4 * (n - 1))))
            return UINT32_MAX;
    }
    return 8 + count * width;
}
