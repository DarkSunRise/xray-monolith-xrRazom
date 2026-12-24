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
