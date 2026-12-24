#pragma once

#include "xrr_headless.h"
#include <chrono>
#ifdef __linux__
#include <malloc.h>
#else
#include <psapi.h>

extern "C" size_t XR_POOL_COMMITTED(void);
#endif

namespace xrr_simulation
{
// Both hooks run on the game thread. Don't walk or optimize the heap
// during normal frames, a fresh start or a server checkpoint.
inline bool replacing_level = false;

inline void heap_sample(const char* phase)
{
    if (!xrr_server_has_flag("-s3_heap_profile")) return;
#ifdef __linux__
    const auto heap = mallinfo2();
    size_t available, reserved, resident;
    vminfo(&available, &reserved, &resident);
    Msg("[s3heap] phase=%s allocated=%zu heap=%zu mapped=%zu rss=%zu", phase, heap.uordblks,
        heap.arena, heap.hblkhd, resident);
#else
    HEAP_SUMMARY heap = {};
    heap.cb = sizeof(heap);
    PROCESS_MEMORY_COUNTERS_EX proc = {};
    proc.cb = sizeof(proc);
    static const auto summary = reinterpret_cast<decltype(&HeapSummary)>(
        GetProcAddress(GetModuleHandleA("kernel32.dll"), "HeapSummary"));
    const bool ok = summary && summary(GetProcessHeap(), 0, &heap);
    GetProcessMemoryInfo(GetCurrentProcess(), reinterpret_cast<PROCESS_MEMORY_COUNTERS*>(&proc), sizeof(proc));
    Msg("[s3heap] phase=%s ok=%d allocated=%zu committed=%zu reserved=%zu private=%zu working=%zu lua=%zu",
        phase, int(ok), heap.cbAllocated, heap.cbCommitted, heap.cbReserved, proc.PrivateUsage, proc.WorkingSetSize,
        XR_POOL_COMMITTED());
#endif
}

inline void release_idle_pages()
{
    // HeapOptimizeResources became available after the game's minimum
    // Windows target. Older systems can reject this optional request.
#ifdef _WIN32
#ifdef HEAP_OPTIMIZE_RESOURCES_CURRENT_VERSION
    HEAP_OPTIMIZE_RESOURCES_INFORMATION info = {HEAP_OPTIMIZE_RESOURCES_CURRENT_VERSION, 0};
    constexpr auto operation = HeapOptimizeResources;
#else
    struct { DWORD version, flags; } info = {1, 0};
    constexpr auto operation = static_cast<HEAP_INFORMATION_CLASS>(3);
#endif
#endif
    using namespace std::chrono;
    const auto start = steady_clock::now();
#ifdef __linux__
    const bool ok = malloc_trim(0) != 0;
#else
    const BOOL ok = HeapSetInformation(GetProcessHeap(), operation, &info, sizeof(info));
#endif
    const auto us = duration_cast<microseconds>(steady_clock::now() - start).count();
    if (xrr_server_has_flag("-s3_profile") || xrr_server_has_flag("-s3_heap_profile"))
        Msg("[s3heap] optimize=%d elapsed_us=%lld", int(ok), us);
    heap_sample("trimmed");
}

inline void level_released()
{
    if (!no_device()) return;
    replacing_level = true;
    heap_sample("unloaded");
}

inline void level_ready()
{
    if (!no_device()) return;
    heap_sample("loaded");
    if (!replacing_level) return;
    replacing_level = false;
    // Let the new level reuse free blocks before returning empty pages.
    // Trimming at disconnect just commits them again on the next load.
    if (!xrr_server_has_flag("-s3_keep_heap")) release_idle_pages();
}
}
