#pragma once

#include "../core/xrr_server_mode.h"

// One binary for the full game, headless QA and online maps. The switches
// reproduce cumulative steps on the same saves. Visible players always keep
// the complete renderer. Drawing a real warmup also needs the stock backend.
namespace xrr_simulation
{
inline unsigned selected_stage = 0;
inline unsigned stage() { return selected_stage; }

// WinMain must reserve the low Lua address range before loading any DLL.
// Core.Params is not ready yet. Match the same space/tab-delimited flags
// without allocating memory or initializing the later Core flag caches.
inline bool startup_flag(const char* args, const char* flag)
{
    const size_t count = strlen(flag);
    while (*args)
    {
        args += strspn(args, " \t");
        const auto size = strcspn(args, " \t");
        if (size == count && !_strnicmp(args, flag, count)) return true;
        args += size;
    }
    return false;
}

// Only the static DX11 executable selects a stage. Tools and older
// backends keep their original renderer and allocator.
inline void configure(const char* args)
{
    const auto has = [args](const char* flag) { return startup_flag(args, flag); };
    if ((!has("-s3_server") && !has("-s3_headless")) || has("-s3_stock_loading") ||
        has("-s3_render_precache") || has("-s3_stage_0")) selected_stage = 0;
    else if (has("-s3_stage_1")) selected_stage = 1;
    else if (has("-s3_stage_2")) selected_stage = 2;
    else if (has("-s3_stage_3")) selected_stage = 3;
    else if (has("-s3_stage_4")) selected_stage = 4;
    else if (has("-s3_stage_5")) selected_stage = 5;
    else selected_stage = 6;
}

inline bool skip_texture_descriptions() { return stage() >= 1; }
inline bool skip_scene() { return stage() >= 2; }
inline bool windowless() { return stage() >= 3; }
inline bool sound_events_only() { return stage() >= 4; }
inline bool skip_ui_draw() { return stage() >= 5; }
inline bool no_device() { return stage() >= 6; }

inline void heard_sound()
{
    static const bool profile = sound_events_only() && xrr_server_has_flag("-s3_profile");
    if (!profile) return;
    static const bool logged = [] { Msg("[s3headless] NPC hearing callback delivered"); return true; }();
    (void)logged;
}
}
