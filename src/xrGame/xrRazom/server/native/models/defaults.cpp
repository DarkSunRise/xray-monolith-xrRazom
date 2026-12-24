#include "stdafx.h"
#include "xrEngine/xr_ioconsole.h"
#include "xrEngine/xr_ioc_cmd.h"

// The simulation still evaluates weapon temperatures, weather and particle
// lifetimes. Keep the corresponding engine defaults without registering the
// GPU console, monitor, shader and capture backends.
Flags32 psDeviceFlags2{};
Flags32 ps_actor_shadow_flags{};
float ps_particle_update_coeff = 1.f;
float sil_glow_max_temp = .15f;
float sil_glow_shot_temp = .004f;
float sil_glow_cool_temp_rate = .01f;
int ps_r2_heatvision = 0;
int heat_vision_cooldown = 1;
float heat_vision_cooldown_time = 20000.f;
int heat_vision_zombie_cold = 0;
int scope_fake_enabled = 1;
int interpolation_based_scope_zoom = 0;
float hud_fov_aim_factor = 0;
int ps_r4_hdr10_pda = 0;
u32 ps_r3_msaa = 0;
u32 ps_r_upscaler_qual_token = 0;
int ps_ssfx_upscaler = 0;
Fvector4 ps_ssfx_volumetric = {1.f, 1.f, 3.f, .07f};
Fvector4 ps_ssfx_wind_trees = {11.f, .15f, .5f, .15f};
Fvector4 ps_ssfx_rain_1 = {2.f, .1f, .6f, 2.f};
Fvector4 ps_ssfx_rain_drops_setup = {2500, 15, 0.f, 0.f};
Fvector4 ps_ssfx_grass_interactive = {0.f, 0.f, 2000.f, 1.f};
Fvector4 ps_ssfx_int_grass_params_1 = {1.f, 1.f, 1.f, 25.f};
Fvector4 ps_ssfx_int_grass_params_2 = {1.f, 5.f, 1.f, 1.f};
float r_rain_exp = 1.f;
float r_rain_k = 99.f;
xr_atomic_u32 current_items{};
BOOL r_wallmarks_static = TRUE;
BOOL r_wallmarks_dynamic = TRUE;
float r_wallmarks_ssa_k = .5f;
BOOL r_blood_decals_on_objects = FALSE;
xr_token* vid_monitor_token = nullptr;
xr_string vid_monitor_name = "Auto";
void render_reshade_effects() {}

namespace xrr_simulation
{
// Some GAMMA modules build their options and DXML registrations before the
// map opens. In particular, the scopes module needs a real vector-valued
// reflex_param, otherwise the map marker callbacks are never registered.
void register_settings()
{
    static Fvector4 reflex{};
    // The weather script writes this on every update, including headless.
    static float gloss = .5f;
    const auto zero = Fvector4().set(0, 0, 0, 0);
    CMD4(CCC_Vector4, "reflex_param", &reflex, zero, Fvector4().set(1000, 1000, 1000, 1000));
    CMD4(CCC_Float, "ssfx_gloss_factor", &gloss, 0.f, 1.f);
    CMD4(CCC_Float, "particle_update_mod", &ps_particle_update_coeff, .04f, 10.f);
    CMD4(CCC_Integer, "r__fakescope", &scope_fake_enabled, 0, 1);
    CMD4(CCC_Float, "hud_fov_aim_factor", &hud_fov_aim_factor, 0.f, 1.f);
    CMD4(CCC_Integer, "interpolation_based_scope_zoom", &interpolation_based_scope_zoom, 0, 1);
    CMD4(CCC_Float, "sil_glow_max_temp", &sil_glow_max_temp, 0.f, 1.f);
    CMD4(CCC_Float, "sil_glow_shot_temp", &sil_glow_shot_temp, 0.f, 1.f);
    CMD4(CCC_Float, "sil_glow_cool_temp_rate", &sil_glow_cool_temp_rate, 0.f, 1.f);
    CMD4(CCC_Integer, "r__heatvision", &ps_r2_heatvision, 0, 1);
    CMD4(CCC_Integer, "heat_vision_cooldown", &heat_vision_cooldown, 0, 1);
    CMD4(CCC_Float, "heat_vision_cooldown_time", &heat_vision_cooldown_time, 0.f, 300000.f);
    CMD4(CCC_Integer, "heat_vision_zombie_cold", &heat_vision_zombie_cold, 0, 1);
    CMD4(CCC_Vector4, "ssfx_wind_trees", &ps_ssfx_wind_trees, zero, Fvector4().set(20, 5, 5, 1));
    CMD4(CCC_Vector4, "ssfx_rain_drops_setup", &ps_ssfx_rain_drops_setup, Fvector4().set(1000, 10, 0, 0), Fvector4().set(5000, 50, 0, 0));
    CMD4(CCC_Vector4, "ssfx_rain_1", &ps_ssfx_rain_1, zero, Fvector4().set(10, 5, 5, 2));
    CMD4(CCC_Vector4, "ssfx_grass_interactive", &ps_ssfx_grass_interactive, zero, Fvector4().set(1, 15, 5000, 1));
    CMD4(CCC_Vector4, "ssfx_int_grass_params_1", &ps_ssfx_int_grass_params_1, zero, Fvector4().set(5, 5, 5, 60));
    CMD4(CCC_Vector4, "ssfx_int_grass_params_2", &ps_ssfx_int_grass_params_2, zero, Fvector4().set(5, 20, 1, 5));
    CMD4(CCC_Float, "r__rain_exp", &r_rain_exp, .1f, 5.f);
    CMD4(CCC_Float, "r__rain_k", &r_rain_k, 10.f, 300.f);
}
}
