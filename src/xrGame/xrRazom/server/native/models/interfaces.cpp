#include "stdafx.h"
#include "PSLibrary.h"
#include "Include/xrRender/RenderDeviceRender.h"
#include "Include/xrRender/UIShader.h"
#include "Include/xrRender/UISequenceVideoItem.h"
#include "Include/xrRender/StatGraphRender.h"
#include "Include/xrRender/ConsoleRender.h"
#include "Include/xrRender/ApplicationRender.h"
#include "Include/xrRender/WallMarkArray.h"
#include "Include/xrRender/StatsRender.h"
#include "Include/xrRender/LensFlareRender.h"
#include "Include/xrRender/ThunderboltRender.h"
#include "Include/xrRender/ThunderboltDescRender.h"
#include "Include/xrRender/RainRender.h"
#include "Include/xrRender/EnvironmentRender.h"
#include "Include/xrRender/FontRender.h"
#include "../../xrr_null_ui.h"

// The engine owns these through FactoryPtr, even for script-created UI
// elements with drawing disabled. Never create a window or a GPU resource.
namespace
{
class RenderDeviceRender final : public IRenderDeviceRender
{
public:
    void Create(HWND window, u32& w, u32& h, float& x, float& y, bool) override
    {
        Reset(window, w, h, x, y);
    }
    void Reset(HWND, u32& w, u32& h, float& x, float& y) override
    {
        w = 1280;
        h = 720;
        x = w * .5f;
        y = h * .5f;
    }
    void OnDeviceCreate(LPCSTR) override { ::Render->create(); }
    void ResourcesGetMemoryUsage(u32& a, u32& b, u32& c, u32& d) override { a = b = c = d = 0; }
    DeviceState GetDeviceState() override { return dsOK; }
    BOOL GetForceGPU_REF() override { return FALSE; }
    u32 GetCacheStatPolys() override { return 0; }
    bool HWSupportsShaderYUV2RGB() override { return false; }
    void Copy(IRenderDeviceRender&) override {}
    void setGamma(float) override {}
    void setBrightness(float) override {}
    void setContrast(float) override {}
    void updateGamma() override {}
    void OnDeviceDestroy(BOOL) override {}
    void ValidateHW() override {}
    void DestroyHW() override {}
    void SetupStates() override {}
    void SetupGPU(BOOL, BOOL, BOOL) override {}
    void overdrawBegin() override {}
    void overdrawEnd() override {}
    void DeferredLoad(BOOL) override {}
    void ResourcesDeferredUpload() override {}
    void ResourcesDeferredUnload() override {}
    void ResourcesDestroyNecessaryTextures() override {}
    void ResourcesStoreNecessaryTextures() override {}
    void ResourcesDumpMemoryUsage() override {}
    void ResourcesPrefetchCreateTexture(LPCSTR) override {}
    void Begin() override {}
    void Clear() override {}
    void End() override {}
    void ClearTarget() override {}
    void SetCacheXform(Fmatrix&, Fmatrix&) override {}
    void SetCacheXform_prev(Fmatrix&, Fmatrix&) override {}
    void OnAssetsChanged() override {}
};

struct UIShader final : IUIShader
{
    void Copy(IUIShader&) override {}
    void create(LPCSTR, LPCSTR, bool) override {}
    bool inited() override { return false; }
};

using UISequenceVideoItem = xrr_simulation::NullVideo;

struct StatGraphRender final : IStatGraphRender
{
    void Copy(IStatGraphRender&) override {}
    void OnDeviceCreate() override {}
    void OnDeviceDestroy() override {}
    void OnRender(CStatGraph&) override {}
};

struct ConsoleRender final : IConsoleRender
{
    void Copy(IConsoleRender&) override {}
    void OnRender(bool) override {}
};

struct ApplicationRender final : IApplicationRender
{
    void Copy(IApplicationRender&) override {}
    void LoadBegin() override {}
    void destroy_loading_shaders() override {}
    void setLevelLogo(LPCSTR) override {}
    void load_draw_internal(CApplication&) override {}
    void KillHW() override {}
};

struct WallMarkArray final : IWallMarkArray
{
    bool has_marks = false;
    void Copy(IWallMarkArray& other) override { has_marks = !other.empty(); }
    void AppendMark(LPCSTR) override { has_marks = true; }
    void clear() override { has_marks = false; }
    bool empty() override { return !has_marks; }
    wm_shader GenerateWallmark() override { return {}; }
};

struct StatsRender final : IStatsRender
{
    void Copy(IStatsRender&) override {}
    void OutData1(CGameFont&) override {}
    void OutData2(CGameFont&) override {}
    void OutData3(CGameFont&) override {}
    void OutData4(CGameFont&) override {}
    void GuardVerts(CGameFont&) override {}
    void GuardDrawCalls(CGameFont&) override {}
    void SetDrawParams(IRenderDeviceRender*) override {}
};

struct FlareRender final : IFlareRender
{
    void Copy(IFlareRender&) override {}
    void CreateShader(LPCSTR, LPCSTR) override {}
    void DestroyShader() override {}
};

struct LensFlareRender final : ILensFlareRender
{
    void Copy(ILensFlareRender&) override {}
    void Render(CLensFlare&, BOOL, BOOL, BOOL) override {}
    void OnDeviceCreate() override {}
    void OnDeviceDestroy() override {}
};

struct ThunderboltRender final : IThunderboltRender
{
    void Copy(IThunderboltRender&) override {}
    void Render(CEffect_Thunderbolt&) override {}
};

struct ThunderboltDescRender final : IThunderboltDescRender
{
    void Copy(IThunderboltDescRender&) override {}
    void CreateModel(LPCSTR) override {}
    void DestroyModel() override {}
};

struct RainRender final : IRainRender
{
    Fsphere bounds{};
    void Copy(IRainRender&) override {}
    void Render(CEffect_Rain&) override {}
    const Fsphere& GetDropBounds() const override { return bounds; }
};

struct EnvDescriptorRender final : IEnvDescriptorRender
{
    void Copy(IEnvDescriptorRender&) override {}
    void OnDeviceCreate(CEnvDescriptor&) override {}
    void OnDeviceDestroy() override {}
};

struct EnvDescriptorMixerRender final : IEnvDescriptorMixerRender
{
    void Copy(IEnvDescriptorMixerRender&) override {}
    void Destroy() override {}
    void Clear() override {}
    void lerp(IEnvDescriptorRender*, IEnvDescriptorRender*) override {}
};

struct EnvironmentRender final : IEnvironmentRender
{
    void Copy(IEnvironmentRender&) override {}
    void OnFrame(CEnvironment&) override {}
    void OnLoad() override {}
    void OnUnload() override {}
    void RenderSky(CEnvironment&, bool) override {}
    void RenderClouds(CEnvironment&) override {}
    void OnDeviceCreate() override {}
    void OnDeviceDestroy() override {}
    const particles_systems::library_interface& particles_systems_library() override
    {
        return xrr_simulation::particle_library();
    }
};

struct FontRender final : IFontRender
{
    void Initialize(LPCSTR, LPCSTR) override {}
    void OnRender(CGameFont&) override {}
};

}

namespace xrr_simulation
{
void install_ui() { UIRender = ui_backend(nullptr); }
void remove_ui() { UIRender = nullptr; }
}

dxRenderFactory RenderFactoryImpl;

#define SIMULATION_FACTORY(Name) \
    I##Name* dxRenderFactory::Create##Name() { return xr_new<Name>(); } \
    void dxRenderFactory::Destroy##Name(I##Name* object) { xr_delete(object); }

SIMULATION_FACTORY(RenderDeviceRender)
SIMULATION_FACTORY(UIShader)
SIMULATION_FACTORY(UISequenceVideoItem)
SIMULATION_FACTORY(StatGraphRender)
SIMULATION_FACTORY(ConsoleRender)
SIMULATION_FACTORY(ApplicationRender)
SIMULATION_FACTORY(WallMarkArray)
SIMULATION_FACTORY(StatsRender)
SIMULATION_FACTORY(FlareRender)
SIMULATION_FACTORY(LensFlareRender)
SIMULATION_FACTORY(ThunderboltRender)
SIMULATION_FACTORY(ThunderboltDescRender)
SIMULATION_FACTORY(RainRender)
SIMULATION_FACTORY(EnvDescriptorRender)
SIMULATION_FACTORY(EnvDescriptorMixerRender)
SIMULATION_FACTORY(EnvironmentRender)
SIMULATION_FACTORY(FontRender)
#undef SIMULATION_FACTORY
