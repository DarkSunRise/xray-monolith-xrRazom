#pragma once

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
