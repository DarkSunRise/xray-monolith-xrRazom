#pragma once

// NPC relevance uses one bit per remote player in a u32. Do not raise this
// without changing both the mask and the object-id allocation strategy.
constexpr int S3_SERVER_PEERS = 32;
static_assert(S3_SERVER_PEERS <= 32, "NPC broadcast mask overflow");

// A simulation host still needs X-Ray's actor, Lua binder and normal game loop.
// Do not use DEDICATED_SERVER here: it disables single-player subsystems.
inline bool xrr_server_mode()
{
    static const bool enabled = [] {
        constexpr char flag[] = "-s3_server";
        for (const char* p = Core.Params; (p = strstr(p, flag)) != nullptr; ++p)
        {
            const char after = p[sizeof(flag) - 1];
            if ((p == Core.Params || p[-1] == ' ' || p[-1] == '\t') &&
                (!after || after == ' ' || after == '\t'))
                return true;
        }
        return false;
    }();
    return enabled;
}

void xrr_server_idle();

inline bool xrr_server_benchmark()
{
    static const bool enabled = xrr_server_mode() && [] {
        constexpr char flag[] = "-s3_bench";
        for (const char* p = Core.Params; (p = strstr(p, flag)) != nullptr; ++p)
        {
            const char after = p[sizeof(flag) - 1];
            if ((p == Core.Params || p[-1] == ' ' || p[-1] == '\t') &&
                (!after || after == ' ' || after == '\t'))
                return true;
        }
        return false;
    }();
    return enabled;
}

void xrr_server_load_tick(u32 interval_us, u32 work_us, bool paused);
