#pragma once

#include "xrr_headless.h"
#include <chrono>

namespace xrr_simulation
{
// The normal unload path can keep zero-reference model bases for reuse.
// In a headless client a long route otherwise retains every visited map.
// Wait for level_Unload so the existing pool can check instance ownership.
inline bool release_idle_models()
{
    return no_device() && !xrr_server_has_flag("-s3_keep_models");
}

inline void release_idle_blocks()
{
    if (!release_idle_models() || !g_pSharedMemoryContainer || xrr_server_has_flag("-s3_keep_shared"))
        return;

    // Release builds do not run the shared memory sweep in mem_compact().
    // Only the ref_smem store is eligible here. Interned strings and motion
    // libraries have different lifetimes and must not be swept with it.
    using Clock = std::chrono::steady_clock;
    const auto start = Clock::now();
    const auto bytes = g_pSharedMemoryContainer->clean();
    if (xrr_server_has_flag("-s3_profile"))
        Msg("[s3headless] unloaded_shared_bytes=%zu sweep_us=%lld", bytes,
            std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - start).count());
}
}
