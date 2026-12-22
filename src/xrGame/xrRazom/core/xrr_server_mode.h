#pragma once

#include "xrr_capacity.h"

template <size_t N>
inline bool xrr_server_has_flag(const char (&flag)[N])
{
    for (const char* p = Core.Params; (p = strstr(p, flag)) != nullptr; ++p)
    {
        const char after = p[N - 1];
        if ((p == Core.Params || p[-1] == ' ' || p[-1] == '\t') &&
            (!after || after == ' ' || after == '\t'))
            return true;
    }
    return false;
}

// A simulation host still needs X-Ray's actor, Lua binder and normal game loop.
// Do not use DEDICATED_SERVER here: it disables single-player subsystems.
inline bool xrr_server_mode()
{
    static const bool enabled = xrr_server_has_flag("-s3_server");
    return enabled;
}

// Draws nothing and leaves the graphics card alone: every server, and a full
// client in automatic checks.
inline bool xrr_headless()
{
    static const bool enabled = xrr_server_mode() || xrr_server_has_flag("-s3_headless");
    return enabled;
}

inline bool xrr_server_benchmark()
{
    static const bool enabled = xrr_server_mode() && xrr_server_has_flag("-s3_bench");
    return enabled;
}

// One map of a lasting world. Players sign in with the coordinator, from any address.
inline bool xrr_server_online()
{
    static const bool enabled = xrr_server_mode() && xrr_server_has_flag("-s3_online");
    return enabled;
}

inline bool xrr_server_travel()
{
    static const bool enabled = xrr_server_online() ||
        (xrr_server_benchmark() && xrr_server_has_flag("-s3_travel"));
    return enabled;
}

inline bool xrr_server_ingame()
{
    static const bool enabled = xrr_server_online() ||
        (xrr_server_travel() && xrr_server_has_flag("-s3_ingame"));
    return enabled;
}

// A full client of a lasting world, started with its address.
inline bool xrr_client_online()
{
    static const bool enabled = !xrr_server_mode() && xrr_server_has_flag("-s3_online");
    return enabled;
}

// A full client that plays on any server with individual travel.
inline bool xrr_client_ingame()
{
    static const bool enabled = xrr_client_online() ||
        (!xrr_server_mode() && xrr_server_has_flag("-s3_ingame"));
    return enabled;
}

// The Steam and standalone transports cannot connect to each other, and init()
// falls back between them by whether Steam runs. Everybody in a world with
// individual travel uses the standalone one: no Steam, one lasting identity.
inline bool xrr_direct_only()
{
    static const bool enabled = xrr_server_ingame() || xrr_client_ingame();
    return enabled;
}

// Loopback comparison runs can disable distance-based pose throttling.
inline bool xrr_server_all_poses()
{
    static const bool enabled = xrr_server_benchmark() && xrr_server_has_flag("-s3_all_poses");
    return enabled;
}

void xrr_server_idle();
void xrr_server_load_tick(u32 interval_us, u32 work_us, bool paused);
