// Standalone release check against xrCore. No game installation or assets needed.
#include "stdafx.h"
#include <thread>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>

// xrCore.lib also contains game logging and startup code. Supply its
// application callbacks without linking xrGame or starting the renderer.
enum Console_mark : int;
bool is_console_mark(Console_mark) { return false; }
void printLuaStack() {}
u32 build_id = 0;
LPCSTR build_date = __DATE__;
LPCSTR get_modded_exes_name() { return "shared_blocks"; }
xr_string get_modded_exes_version_string() { return {}; }

#define SHARED_CHECK(condition) do { if (!(condition)) { \
    std::fprintf(stderr, "shared block check failed at %d: %s\n", __LINE__, #condition); \
    std::abort(); } } while (false)

int main()
{
    smem_container blocks;
    SHARED_CHECK(!g_pSharedMemoryContainer);
    g_pSharedMemoryContainer = &blocks;
    {
        u32 a[] = {1, 2, 3}, b[] = {4, 5, 6};
        ref_smem<u32> first, second;
        first.create(0, 3, a);
        first.create(0, 3, a);
        SHARED_CHECK(first.ref_count() == 1);
        second.create(0, 3, b);
        SHARED_CHECK(first != second && blocks.clean() == 0);
        second = first;
        SHARED_CHECK(first == second && first.ref_count() == 2);
        SHARED_CHECK(blocks.clean() == sizeof(b));
        SHARED_CHECK(first[0] == 1 && second[2] == 3);
    }
    SHARED_CHECK(blocks.clean() == 3 * sizeof(u32));
    SHARED_CHECK(blocks.clean() == 0);

    // All workers intentionally reuse CRC and length. Every create races
    // with a sweep. A held block must stay readable and deduplicated.
    std::atomic<unsigned> ready{0}, finished{0};
    std::atomic<bool> start{false};
    constexpr unsigned workers = 4, iterations = 25000;
    std::thread threads[workers];
    for (unsigned id = 0; id < workers; ++id)
    {
        threads[id] = std::thread([&, id] {
            ++ready;
            while (!start.load()) std::this_thread::yield();
            for (unsigned n = 0; n < iterations; ++n)
            {
                u32 payload[] = {(n + id) % 17, n % 23, 42};
                ref_smem<u32> first, second;
                first.create(7, 3, payload);
                ref_smem<u32> keep(first);
                second.create(7, 3, payload);
                SHARED_CHECK(first == second && keep.ref_count() >= 3);
                SHARED_CHECK(!std::memcmp(*keep, payload, sizeof(payload)));
            }
            ++finished;
        });
    }
    while (ready.load() != workers) std::this_thread::yield();
    start.store(true);
    size_t released = 0, sweeps = 0;
    do
    {
        released += blocks.clean();
        ++sweeps;
        std::this_thread::yield();
    } while (finished.load() != workers);
    for (auto& worker : threads) worker.join();
    released += blocks.clean();
    SHARED_CHECK(sweeps && released && !blocks.clean());
    g_pSharedMemoryContainer = nullptr;
    std::printf("PASS %u pairs, %zu concurrent sweeps, %zu payload bytes released\n",
        workers * iterations, sweeps, released);
}
