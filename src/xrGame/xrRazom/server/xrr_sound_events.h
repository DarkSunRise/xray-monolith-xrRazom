#pragma once

#include "xrr_headless.h"

namespace xrr_simulation
{
// The engine already simulates emitters without a playback target. Leave
// the target pool empty, keep the same clock, occlusion model, source
// metadata, emitter state machine and event delivery to the level.
class SoundEvents final : public CSoundRender_Core
{
    Fvector listener{};

public:
    void _initialize(int stage) override
    {
        if (!stage) return;
        Timer.Start();
        fTimer_Value = Timer.GetElapsed_sec();
        cache.stats_clear();
        bReady = TRUE;
        Msg("[s3headless] sound events only, no OpenAL device or mixer");
    }

    void _clear() override { CSoundRender_Core::_clear(); }
    void _restart() override {}
    void default_device_changed() override {}
    void set_master_volume(float) override {}
    void update_listener(const Fvector& position, const Fvector&, const Fvector&, float) override
    {
        listener = position;
    }
    const Fvector& listener_position() override { return listener; }
    void set_listener(const CSoundRender_Environment&) override {}
    void get_listener(CSoundRender_Environment& env) override { env.set_identity(); }
    void commit() override {}
    u32 reverb_slot() const override { return u32(-1); }
};

inline CSoundRender_Core* create_sound()
{
#ifdef S3_NATIVE
    return xr_new<SoundEvents>();
#else
    if (sound_events_only()) return xr_new<SoundEvents>();
    SoundRenderA = xr_new<CSoundRender_CoreA>();
    return SoundRenderA;
#endif
}
}
