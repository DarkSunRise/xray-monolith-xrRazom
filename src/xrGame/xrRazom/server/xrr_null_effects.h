#pragma once

#include "xrr_headless.h"

// Only replace render interfaces. CEnvironment, weather interpolation,
// simulation time, ambient sound events and particle lifetimes still run.
namespace xrr_simulation
{
class NullEnvironmentRender final : public IEnvironmentRender
{
public:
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
        return RImplementation.PSLibrary;
    }
};

class NullEnvDescriptorRender final : public IEnvDescriptorRender
{
public:
    void Copy(IEnvDescriptorRender&) override {}
    void OnDeviceCreate(CEnvDescriptor&) override {}
    void OnDeviceDestroy() override {}
};

class NullEnvDescriptorMixerRender final : public IEnvDescriptorMixerRender
{
public:
    void Copy(IEnvDescriptorMixerRender&) override {}
    void Destroy() override {}
    void Clear() override {}
    void lerp(IEnvDescriptorRender*, IEnvDescriptorRender*) override {}
};

class NullRainRender final : public IRainRender
{
public:
    void Copy(IRainRender&) override {}
    void Render(CEffect_Rain&) override {}
    const Fsphere& GetDropBounds() const override
    {
        static const Fsphere empty{};
        return empty;
    }
};

class NullThunderboltRender final : public IThunderboltRender
{
public:
    void Copy(IThunderboltRender&) override {}
    void Render(CEffect_Thunderbolt&) override {}
};

class NullThunderboltDescRender final : public IThunderboltDescRender
{
public:
    void Copy(IThunderboltDescRender&) override {}
    void CreateModel(LPCSTR) override {}
    void DestroyModel() override {}
};

class NullLensFlareRender final : public ILensFlareRender
{
public:
    void Copy(ILensFlareRender&) override {}
    void Render(CLensFlare&, BOOL, BOOL, BOOL) override {}
    void OnDeviceCreate() override {}
    void OnDeviceDestroy() override {}
};

class NullFlareRender final : public IFlareRender
{
public:
    void Copy(IFlareRender&) override {}
    void CreateShader(LPCSTR, LPCSTR) override {}
    void DestroyShader() override {}
};
}
