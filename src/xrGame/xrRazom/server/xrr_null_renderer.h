#pragma once

#include "xrr_headless.h"
#include "../../../Layers/xrRender/ResourceManager.h"

// Keep the device interface and resource registry used by CPU model code.
// No render window, presentation surface, display mode or device reset.
namespace xrr_simulation
{
class OffscreenRenderer : public dxRenderDeviceRender
{
public:
    void Create(HWND, u32& width, u32& height, float& half_w, float& half_h, bool) override
    {
        sizes(width, height, half_w, half_h);
        create_backend();
        Resources = xr_new<CResourceManager>();
    }

    void Reset(HWND, u32& width, u32& height, float& half_w, float& half_h) override
    {
        sizes(width, height, half_w, half_h);
    }

    void DestroyHW() override
    {
        xr_delete(Resources);
        release_backend();
    }

    void updateGamma() override {}
    void SetupStates() override {}
    void ValidateHW() override {}
    bool SwitchOutputMonitor(HMONITOR, HWND, u32, u32&, u32&) override { return false; }
    DeviceState GetDeviceState() override { return dsOK; }
    void Begin() override {}
    void Clear() override {}
    void ClearTarget() override {}
    void End() override {}
    void overdrawBegin() override {}
    void overdrawEnd() override {}

protected:
    static void sizes(u32& width, u32& height, float& half_w, float& half_h)
    {
        width = 1280;
        height = 720;
        half_w = width * .5f;
        half_h = height * .5f;
    }

    virtual void create_backend()
    {
        ID3D11Device* device = nullptr;
        ID3D11DeviceContext* context = nullptr;
        R_CHK(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0,
            nullptr, 0, D3D11_SDK_VERSION, &device, &HW.FeatureLevel, &context));
        R_CHK(device->QueryInterface(&HW.pDevice));
        R_CHK(context->QueryInterface(&HW.pContext));
        _RELEASE(context);
        _RELEASE(device);
        Msg("[s3headless] offscreen WARP, no swap chain");
    }

    virtual void release_backend()
    {
        _RELEASE(HW.pContext);
        _RELEASE(HW.pDevice);
    }
};

// Keep the clock, viewport and model library contract of the same game
// binary. No presentation, driver, command stream, GPU cache or uploads.
class NullRenderer final : public OffscreenRenderer
{
public:
    void OnDeviceCreate(LPCSTR) override { ::Render->create(); }
    void OnDeviceDestroy(BOOL) override {}
    void DeferredLoad(BOOL) override {}
    void ResourcesDeferredUpload() override
    {
        if (xrr_server_has_flag("-s3_profile")) Resources->Dump(true);
    }
    void ResourcesDeferredUnload() override {}
    void ResourcesGetMemoryUsage(u32& m, u32& n, u32& lm, u32& ln) override { m = n = lm = ln = 0; }
    void ResourcesDestroyNecessaryTextures() override {}
    void ResourcesStoreNecessaryTextures() override {}
    void ResourcesDumpMemoryUsage() override {}
    void ResourcesPrefetchCreateTexture(LPCSTR) override {}
    bool HWSupportsShaderYUV2RGB() override { return false; }
    BOOL GetForceGPU_REF() override { return FALSE; }
    u32 GetCacheStatPolys() override { return 0; }
    void SetCacheXform(Fmatrix&, Fmatrix&) override {}
    void SetCacheXform_prev(Fmatrix&, Fmatrix&) override {}
    void OnAssetsChanged() override {}

private:
    void create_backend() override
    {
        R_ASSERT(!HW.pDevice && !HW.pContext && !HW.m_pSwapChain);
        Msg("[s3headless] NullRenderer, no D3D device, context or swap chain");
    }

    void release_backend() override
    {
        R_ASSERT(!HW.pDevice && !HW.pContext && !HW.m_pSwapChain);
    }
};
}
