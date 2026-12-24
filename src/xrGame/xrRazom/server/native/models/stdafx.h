#pragma once

// CPU side of the existing OGF, skeleton and particle code. Do not include
// any of the renderer PCHs here. There are no device resources in this build.
// Use the original CPU-only light path without any deferred shadow passes.
#define R_R1 1
#define R_R2 2
#define R_R3 3
#define R_R4 4
#define RENDER R_R1
#include "xrEngine/stdafx.h"
#include "xrEngine/Render.h"
#include "xrEngine/Fmesh.h"
#include "xrEngine/bone.h"
#include "xrEngine/IGame_Persistent.h"
#include "xrEngine/IRenderable.h"
#include "xrServerEntities/smart_cast.h"
#include "xrCore/profiler.h"
#include "../../xrr_headless.h"

#include "xrParticles/psystem.h"
class CSkeletonX;
namespace PS {class CPEDef; class CPGDef;}
class light;
class CPSLibrary;
namespace xrr_simulation
{
IRenderVisual* create_particle_effect(LPCSTR name);
CPSLibrary& particle_library();
void defer_light(light* object);
}
class CTexture;
class ref_geom;
using ref_shader = std::nullptr_t;
