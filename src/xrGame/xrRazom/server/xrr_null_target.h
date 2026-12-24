#pragma once

#include "xrr_headless.h"
#include "xrr_loading.h"
#include "xrr_hit_mesh.h"

// The camera and UI still ask for a viewport. Postprocessing has no
// consumers on a map server or a hidden QA client.
namespace xrr_simulation
{
class NullTarget final : public IRender_Target
{
public:
    void set_blur(float) override {}
    void set_gray(float) override {}
    void set_duality_h(float) override {}
    void set_duality_v(float) override {}
    void set_noise(float) override {}
    void set_noise_scale(float) override {}
    void set_noise_fps(float) override {}
    void set_color_base(u32) override {}
    void set_color_gray(u32) override {}
    void set_color_add(const Fvector&) override {}
    u32 get_width() override { return Device.dwWidth; }
    u32 get_height() override { return Device.dwHeight; }
    void set_cm_imfluence(float) override {}
    void set_cm_interpolate(float) override {}
    void set_cm_textures(const shared_str&, const shared_str&) override {}
};

inline IRender_Target* target(IRender_Target* real)
{
    if (!skip_scene()) return real;
    static NullTarget viewport;
    return &viewport;
}

// CPU models still own skeletons, bone transforms and collision geometry.
// Particle definitions provide gameplay timing and completion callbacks.
template<class Renderer>
inline void create_models(Renderer& render)
{
    render.Models = xr_new<CModelPool>();
    xrr_loading::Phases phases;
    render.PSLibrary.OnCreate();
    phases.done("particle_library");
    Device.ModelDefferClear = xr_make_delegate(render.Models, &CModelPool::DeleteQueuedDeffer);
    Msg("[s3headless] stage=%u CPU models and lights, no scene targets", stage());
}

template<class Renderer>
inline void destroy_models(Renderer& render)
{
    if (no_device() && xrr_server_has_flag("-s3_profile")) HitMesh::report();
    xr_delete(render.Models);
    render.PSLibrary.OnDestroy();
    Device.seqFrame.Remove(&render);
    Device.ModelDefferClear.clear();
}
}
