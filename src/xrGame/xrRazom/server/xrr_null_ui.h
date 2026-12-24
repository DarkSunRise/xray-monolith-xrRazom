#pragma once

#include "xrr_headless.h"
#include "../../../Include/xrRender/UIRender.h"
#include "../../../Include/xrRender/UISequenceVideoItem.h"

namespace xrr_simulation
{
// The UI owns game state (dialogs, trades, tasks, script callbacks). Keep
// updates and text metrics. Never submit vertices or ask the driver for a texture.
class NullUI final : public IUIRender
{
public:
    void CreateUIGeom() override {}
    void DestroyUIGeom() override {}
    void SetShader(IUIShader&) override {}
    void SetAlphaRef(int) override {}
    void SetScissor(Irect*) override {}
    void GetActiveTextureResolution(Fvector2& size) override { size.set(1.f, 1.f); }
    bool GetTextureResolution(LPCSTR, Fvector2& size) override { size.set(0.f, 0.f); return false; }
    void PushPoint(float, float, float, u32, float, float) override {}
    void StartPrimitive(u32, ePrimitiveType, ePointType) override {}
    void FlushPrimitive() override {}
    LPCSTR UpdateShaderName(LPCSTR, LPCSTR name) override { return name; }
    void CacheSetXformWorld(const Fmatrix&) override {}
    void CacheSetCullMode(CullMode) override {}
};

inline IUIRender* ui_backend(IUIRender* renderer)
{
    if (!skip_ui_draw()) return renderer;
    static NullUI sink;
    Msg("[s3headless] UI logic only, no drawing or video");
    return &sink;
}

class NullVideo final : public IUISequenceVideoItem
{
public:
    void Copy(IUISequenceVideoItem&) override {}
    bool HasTexture() override { return false; }
    void CaptureTexture() override {}
    void ResetTexture() override {}
    BOOL video_IsPlaying() override { return FALSE; }
    void video_Sync(u32) override {}
    void video_Play(BOOL, u32) override {}
    void video_Stop() override {}
};
}
