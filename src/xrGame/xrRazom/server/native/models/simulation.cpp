#include "stdafx.h"
#include "../simulation.h"
#include "FBasicVisual.h"
#include "PSLibrary.h"
#include "ModelPool.h"
#include "Light_DB.h"
#include "xrEngine/IGame_Level.h"
#include "xrEngine/x_ray.h"
#include "../../xrr_model_unload.h"
#include "../../xrr_null_target.h"

namespace xrr_simulation
{
namespace
{
// Retain the state read back by game code. There are no draw calls, shadow
// maps, light probes or post-processing passes on the simulation host.
class ObjectLighting final : public IRender_ObjectSpecific
{
    float cube[6]{};
public:
    void force_mode(u32) override {}
    float get_luminocity() override { return 0.f; }
    float get_luminocity_hemi() override { return .5f; }
    float* get_luminocity_hemi_cube() override { return cube; }
};

class Glow final : public IRender_Glow
{
    bool active = false;
public:
    void set_active(bool value) override { active = value; }
    bool get_active() override { return active; }
    void set_position(const Fvector&, float) override {}
    void set_direction(const Fvector&) override {}
    void set_radius(float) override {}
    void set_texture(LPCSTR) override {}
    void set_color(const Fcolor&) override {}
    void set_color(float, float, float) override {}
};

class Graph final : public IDSGraphManager
{
public:
    void add_Static(IRenderVisual*, CFrustum&, u32) override {}
    void add_Dynamic(IRenderVisual*, Fmatrix*) override {}
    void add_RenderableUI(IRenderable*) override {}
    void set_Object(IRenderable* object) override { val_pObject = object; }
};

class Simulation final : public IRender_interface, public pureFrame
{
    CLight_DB lights;
    Graph ui;
    xr_vector<light*> pending;

    void clear_lights()
    {
        for (auto object : pending) xr_delete(object);
        pending.clear();
    }

public:
    CModelPool* Models = nullptr;
    CPSLibrary PSLibrary;

    Simulation()
    {
        hud_loading = false;
        m_MSAASample = 0;
    }

    void create() override
    {
        Device.seqFrame.Add(this, REG_PRIORITY_HIGH + 0x12345678);
        create_models(*this);
    }
    void destroy() override
    {
        clear_lights();
        destroy_models(*this);
    }
    void OnFrame() override
    {
        Models->DeleteQueue();
        clear_lights();
    }
    void defer(light* object)
    {
        if (std::find(pending.begin(), pending.end(), object) == pending.end())
            pending.push_back(object);
    }
    void level_Load(IReader* level) override
    {
        R_ASSERT(!b_loaded && g_pGameLevel);
        pApp->LoadBegin();
        lights.Load(level);
        lights.LoadHemi();
        pApp->LoadEnd();
        b_loaded = TRUE;
    }
    void level_Unload() override
    {
        if (!b_loaded) return;
        lights.Unload();
        clear_lights();
        if (release_idle_models() || psDeviceFlags2.test(rsClearModels | rsClearAllResources))
        {
            Models->ClearPool(true);
            release_idle_blocks();
        }
        b_loaded = FALSE;
    }

    IRender_ObjectSpecific* ros_create(IRenderable*) override { return xr_new<ObjectLighting>(); }
    void ros_destroy(IRender_ObjectSpecific*& object) override { xr_delete(object); }
    IRender_Light* light_create() override { return lights.Create(); }
    IRender_Glow* glow_create() override { return xr_new<Glow>(); }

    IRenderVisual* model_CreateParticles(LPCSTR name) override
    {
        if (auto effect = PSLibrary.FindPED(name)) return Models->CreatePE(effect);
        auto group = PSLibrary.FindPGD(name);
        R_ASSERT3(group, "Missing particle effect or group", name);
        return Models->CreatePG(group);
    }
    IRenderVisual* model_Create(LPCSTR name, IReader* reader) override { return Models->Create(name, reader); }
    IRenderVisual* model_CreateChild(LPCSTR name, IReader* reader) override { return Models->CreateChild(name, reader); }
    IRenderVisual* model_Duplicate(IRenderVisual* visual) override
    {
        return Models->Instance_Duplicate(static_cast<dxRender_Visual*>(visual));
    }
    void model_Delete(IRenderVisual*& visual, BOOL discard) override
    {
        auto object = static_cast<dxRender_Visual*>(visual);
        if (Models) Models->Delete(object, discard);
        visual = nullptr;
    }
    void model_Delete_Deffered(IRenderVisual*& visual) override
    {
        auto object = static_cast<dxRender_Visual*>(visual);
        Models->DeleteDeffered(object);
        visual = nullptr;
    }
    void model_Logging(BOOL enable) override { Models->Logging(enable); }
    void models_Prefetch() override { Models->Prefetch(); }
    void models_PrefetchOne(LPCSTR name, bool check) override { Models->Prefetch_One(name, check); }
    void models_Clear(BOOL complete) override
    {
        if (!complete && b_loaded && g_pGameLevel && !g_pGameLevel->bReady &&
            (release_idle_models() || psDeviceFlags2.test(rsClearModels | rsClearAllResources))) return;
        Models->ClearPool(complete);
    }
    bool models_Exists(LPCSTR name, bool skip) override { return Models->Exists(name, skip); }

    IRender_Target* getTarget() override { return target(nullptr); }
    IDSGraphManager* GetUI3DGraph() override { return &ui; }
    GenerationLevel get_generation() override { return GENERATION_R2; }
    DWORD get_dx_level() override { return 0; }
    bool is_sun_static() override { return false; }
    u32 active_phase() override { return phase; }
    IRender_Sector* getSector(int) override { return nullptr; }
    IRenderVisual* getVisual(int) override { return nullptr; }
    IRender_Sector* detectSector(const Fvector&) override { return nullptr; }
    HRESULT shader_compile(LPCSTR, const DWORD*, UINT, LPCSTR, LPCSTR, DWORD, void*& result) override
    {
        result = nullptr;
        return -1;
    }
    LPCSTR getShaderPath() override { return ""; }
    void reset_begin() override {}
    void reset_end() override {}
    void flush() override {}
    void add_Occluder(Fbox2&) override {}
    void add_StaticWallmark(const wm_shader&, const Fvector&, float, CDB::TRI*, Fvector*) override {}
    void add_StaticWallmark(IWallMarkArray*, const Fvector&, float, CDB::TRI*, Fvector*, float, bool, bool) override {}
    void add_StaticWallmark(IWallMarkArray*, const Fvector&, float, CDB::TRI*, Fvector*, float, bool, float) override {}
    void add_SkeletonWallmark(const Fmatrix*, IKinematics*, IWallMarkArray*, const Fvector&, const Fvector&, float, float, bool) override {}
    void clear_static_wallmarks() override {}
    void remove_SkeletonWallmarksFromObject(IKinematics*) override {}
    void update_Wallmarks() override {}
    BOOL occ_visible(vis_data&) override { return TRUE; }
    BOOL occ_visible(Fbox&) override { return TRUE; }
    BOOL occ_visible(sPoly&) override { return TRUE; }
    void Calculate() override {}
    void Render() override {}
    void RenderUI3DDirect() override {}
    void RenderToTarget(RRT) override {}
    void TakeScreenshot(LPCSTR, Fvector2, DxEncoding) override {}
    void Screenshot(ScreenshotMode, LPCSTR) override {}
    void Screenshot(ScreenshotMode, CMemoryWriter&) override {}
    void ScreenshotAsyncBegin() override {}
    void ScreenshotAsyncEnd(CMemoryWriter&) override {}
    void ScreenshotImpl(ScreenshotMode, LPCSTR, CMemoryWriter*) override {}
    void rmNear() override {}
    void rmFar() override {}
    void rmNormal() override {}
};

Simulation* renderer = nullptr;
}

void register_settings();
void install_ui();
void remove_ui();

void install_renderer()
{
    renderer = xr_new<Simulation>();
    Render = renderer;
    register_settings();
    install_ui();
}

void remove_renderer()
{
    remove_ui();
    xr_delete(renderer);
    Render = nullptr;
}

CPSLibrary& particle_library() { return renderer->PSLibrary; }

IRenderVisual* create_particle_effect(LPCSTR name)
{
    auto effect = particle_library().FindPED(name);
    R_ASSERT3(effect, "Missing particle effect", name);
    return renderer->Models->CreatePE(effect);
}

void defer_light(light* object) { renderer->defer(object); }
}
