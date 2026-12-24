#pragma once

#include "xrr_headless.h"
#include <atomic>
#include <chrono>

namespace xrr_simulation
{
// Cumulative time inside individual loads. Calls can overlap across threads,
// so the total is not an interval to subtract from the startup stopwatch.
class ContentProfile
{
    using Clock = std::chrono::steady_clock;
    struct Counter
    {
        std::atomic<u64> count{0};
        std::atomic<u64> micros{0};
    };
    static bool enabled()
    {
        static const bool profile = xrr_server_has_flag("-s3_profile");
        return no_device() && profile;
    }

    Counter* counter = nullptr;
    Clock::time_point start;

    static Counter& models() { static Counter c; return c; }
    static Counter& sounds() { static Counter c; return c; }

public:
    inline static std::atomic<u64> indexed_clips{0}, decoded_clips{0}, decoded_key_bytes{0};
    inline static std::atomic<u64> indexed_key_bytes{0}, verified_tracks{0};
    inline static std::atomic<u64> all_indices{0}, used_indices{0}, checked_faces{0};
    // Explicit equivalence runs only. Regular timing samples do not log
    // individual sources, which adds substantial work to an eager load.
    static bool auditing()
    {
        static const bool audit = no_device() && xrr_server_has_flag("-s3_media_profile");
        return audit;
    }

    template <class Source>
    static void sound(const Source& s)
    {
        if (!auditing()) return;
        const float fields[] = {s.fTimeTotal, s.m_fBaseVolume, s.m_fMinDist, s.m_fMaxDist, s.m_fMaxAIDist};
        const char* name = s.fname.c_str() ? s.fname.c_str() : "";
        Msg("[s3media] sound=%08x channels=%u bytes=%u type=%u timing_volume_distances=%08x",
            crc32(name, u32(strlen(name))), u32(s.m_wformat.nChannels), s.dwBytesTotal, s.m_uGameType,
            crc32(fields, sizeof(fields)));
    }

    static u32 geometry(const void* data, u32 bytes, u32 links, u32 count)
    {
        const u32 value = crc32(data, bytes);
        if (auditing()) Msg("[s3media] geometry=%08x links=%u count=%u", value, links, count);
        return value;
    }

    enum Kind { Model, SoundInfo };
    explicit ContentProfile(Kind kind)
    {
        if (!enabled()) return;
        counter = kind == Model ? &models() : &sounds();
        start = Clock::now();
    }

    ~ContentProfile()
    {
        if (!counter) return;
        const auto dt = std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - start);
        counter->micros.fetch_add(dt.count(), std::memory_order_relaxed);
        counter->count.fetch_add(1, std::memory_order_relaxed);
    }

    static void report()
    {
        if (!enabled()) return;
        Msg("[s3headless] progressive_indices=%llu collision_indices=%llu verified_triangles=%llu",
            all_indices.load(), used_indices.load(), checked_faces.load());
        Msg("[s3headless] clips=%llu decoded=%llu indexed_bytes=%llu decoded_bytes=%llu verified_tracks=%llu",
            indexed_clips.load(), decoded_clips.load(), indexed_key_bytes.load(), decoded_key_bytes.load(),
            verified_tracks.load());
        Msg("[s3headless] models=%llu model_us=%llu sounds=%llu sound_us=%llu",
            models().count.load(), models().micros.load(), sounds().count.load(), sounds().micros.load());
        if (g_pSharedMemoryContainer)
        {
            size_t bytes = 0;
            g_pSharedMemoryContainer->stat_economy(&bytes);
            Msg("[s3headless] shared_blocks_bytes=%zu", bytes);
        }
    }
};
}
