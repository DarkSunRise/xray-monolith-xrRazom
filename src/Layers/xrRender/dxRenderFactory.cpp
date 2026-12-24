#include "stdafx.h"
#include "dxRenderFactory.h"

#include "dxStatGraphRender.h"
#include "dxConsoleRender.h"
#ifndef _EDITOR
#include "dxThunderboltRender.h"
#include "dxThunderboltDescRender.h"
#include "dxRainRender.h"
#include "dxLensFlareRender.h"
#include "dxImGuiRender.h"
#include "dxEnvironmentRender.h"

#include "dxRenderDeviceRender.h"
#if defined(USE_DX11)
#include "../../xrGame/xrRazom/server/xrr_null_renderer.h"
#include "../../xrGame/xrRazom/server/xrr_null_ui.h"
#include "../../xrGame/xrRazom/server/xrr_null_effects.h"
#endif
#include "dxObjectSpaceRender.h"
#endif // _EDITOR

#include "dxFontRender.h"
#include "dxApplicationRender.h"
#include "dxWallMarkArray.h"
#include "dxStatsRender.h"
#include "dxUISequenceVideoItem.h"
#include "dxUIShader.h"

dxRenderFactory RenderFactoryImpl;

//# include "dx##Class.h" \

#define RENDER_FACTORY_IMPLEMENT(Class) \
	I##Class* dxRenderFactory::Create##Class() \
{ \
	return xr_new<dx##Class>(); \
} \
	void dxRenderFactory::Destroy##Class(I##Class *pObject)\
{ \
	xr_delete((dx##Class*&)pObject); \
}
#ifndef _EDITOR
#if defined(USE_DX11)
IUISequenceVideoItem* dxRenderFactory::CreateUISequenceVideoItem()
{
	if (UIRender && xrr_simulation::skip_ui_draw()) return xr_new<xrr_simulation::NullVideo>();
	return xr_new<dxUISequenceVideoItem>();
}

void dxRenderFactory::DestroyUISequenceVideoItem(IUISequenceVideoItem* video)
{
	xr_delete(video);
}
#else
RENDER_FACTORY_IMPLEMENT(UISequenceVideoItem)
#endif
RENDER_FACTORY_IMPLEMENT(UIShader)
RENDER_FACTORY_IMPLEMENT(StatGraphRender)
RENDER_FACTORY_IMPLEMENT(ConsoleRender)
#if defined(USE_DX11)
IRenderDeviceRender* dxRenderFactory::CreateRenderDeviceRender()
{
	if (xrr_simulation::no_device()) return xr_new<xrr_simulation::NullRenderer>();
	if (xrr_simulation::windowless()) return xr_new<xrr_simulation::OffscreenRenderer>();
	return xr_new<dxRenderDeviceRender>();
}

void dxRenderFactory::DestroyRenderDeviceRender(IRenderDeviceRender* renderer)
{
	xr_delete(renderer);
}
#else
RENDER_FACTORY_IMPLEMENT(RenderDeviceRender)
#endif
#	ifdef DEBUG
		RENDER_FACTORY_IMPLEMENT(ObjectSpaceRender)
#	endif // DEBUG
RENDER_FACTORY_IMPLEMENT(ApplicationRender)
RENDER_FACTORY_IMPLEMENT(WallMarkArray)
RENDER_FACTORY_IMPLEMENT(StatsRender)
#endif // _EDITOR

#ifndef _EDITOR
#if defined(USE_DX11)
#define RENDER_FACTORY_EFFECT(Class) \
	I##Class* dxRenderFactory::Create##Class() \
	{ \
		if (UIRender && xrr_simulation::no_device()) return xr_new<xrr_simulation::Null##Class>(); \
		return xr_new<dx##Class>(); \
	} \
	void dxRenderFactory::Destroy##Class(I##Class* effect) { xr_delete(effect); }
#else
#define RENDER_FACTORY_EFFECT RENDER_FACTORY_IMPLEMENT
#endif
RENDER_FACTORY_EFFECT(ThunderboltRender)
RENDER_FACTORY_EFFECT(ThunderboltDescRender)
RENDER_FACTORY_EFFECT(RainRender)
RENDER_FACTORY_EFFECT(LensFlareRender)
RENDER_FACTORY_IMPLEMENT(ImGuiRender)
RENDER_FACTORY_EFFECT(EnvironmentRender)
RENDER_FACTORY_EFFECT(EnvDescriptorMixerRender)
RENDER_FACTORY_EFFECT(EnvDescriptorRender)
RENDER_FACTORY_EFFECT(FlareRender)
#undef RENDER_FACTORY_EFFECT
#endif
RENDER_FACTORY_IMPLEMENT(FontRender)
