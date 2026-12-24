#pragma once

#include "../core/xrr_server_mode.h"

// One binary for the full game, headless QA and online maps. The switches
// reproduce cumulative steps on the same saves. Visible players always keep
// the complete renderer. Drawing a real warmup also needs the stock backend.
namespace xrr_simulation
{
inline unsigned selected_stage = 0;
inline unsigned stage() { return selected_stage; }

// Called only by the static DX11 executable, once Core has parsed its
// arguments. Global renderer objects, tools and older backends stay stock.
inline void configure()
{
    selected_stage = []() -> unsigned
    {
        if (!xrr_headless() || xrr_server_has_flag("-s3_stock_loading") ||
            xrr_server_has_flag("-s3_render_precache") || xrr_server_has_flag("-s3_stage_0"))
            return 0;
        if (xrr_server_has_flag("-s3_stage_1")) return 1;
        if (xrr_server_has_flag("-s3_stage_2")) return 2;
        if (xrr_server_has_flag("-s3_stage_3")) return 3;
        if (xrr_server_has_flag("-s3_stage_4")) return 4;
        if (xrr_server_has_flag("-s3_stage_5")) return 5;
        return 6;
    }();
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
