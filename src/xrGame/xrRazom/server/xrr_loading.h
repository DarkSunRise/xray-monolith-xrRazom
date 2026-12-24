#pragma once

#include "../core/xrr_server_mode.h"
#include <chrono>

namespace xrr_loading
{
// One switch for paired runs on the same binary and the same saves.
inline bool enabled()
{
    static const bool use = (xrr_headless() || xrr_client_online()) && !xrr_server_has_flag("-s3_stock_loading");
    return use;
}

inline bool skip_visuals()
{
    return enabled() && xrr_headless();
}

// OnFrame must see the real countdown (including frame 5). Only remove
// the renderer's busy wait. The simulation has its own tick scheduler.
inline bool uncapped_precache(u32 frames_left)
{
    return frames_left && skip_visuals();
}

// Keep running FrameMove, including the game_loaded event at frame 5.
// The final Begin/End pair releases the temporary light and textures.
inline bool skip_precache_draw(u32 frames_left)
{
    static const bool render = xrr_server_has_flag("-s3_render_precache");
    return frames_left > 1 && !render && skip_visuals();
}

// Keep process CPU time separate from time spent waiting for other workers.
class Phases
{
    using Clock = std::chrono::steady_clock;
    const bool active = xrr_server_has_flag("-s3_profile");
    Clock::time_point last;
    unsigned long long cpu = 0;

    static unsigned long long used()
    {
#ifdef __linux__
        timespec spent{};
        if (clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &spent)) return 0;
        return spent.tv_sec * 1000000ull + spent.tv_nsec / 1000;
#else
        FILETIME created, exited, kernel, user;
        if (!GetProcessTimes(GetCurrentProcess(), &created, &exited, &kernel, &user)) return 0;
        const auto ticks = [](FILETIME t) { return (static_cast<unsigned long long>(t.dwHighDateTime) << 32) | t.dwLowDateTime; };
        return (ticks(kernel) + ticks(user)) / 10;
#endif
    }

public:
    Phases() { reset(); }
    void reset()
    {
        if (active) { last = Clock::now(); cpu = used(); }
    }
    void done(const char* stage)
    {
        if (!active) return;
        const auto now = Clock::now();
        const auto total = used();
        Msg("[s3load] phase=%s wall_us=%lld cpu_us=%llu", stage,
            std::chrono::duration_cast<std::chrono::microseconds>(now - last).count(),
            total > cpu ? total - cpu : 0);
        last = now;
        cpu = total;
    }
};

// PreCache and End both run on the device thread. A new PreCache call
// replaces the countdown, so it also resets the start of the sample.
inline Phases& precache()
{
    static Phases timer;
    return timer;
}
}
