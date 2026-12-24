#ifndef hashed_alpha_h_included
#define hashed_alpha_h_included

#ifndef HASHED_ALPHA_DEFAULT_MODE
#	define HASHED_ALPHA_DEFAULT_MODE 0
#endif

#ifndef HASHED_ALPHA_DEFAULT_GRASS
#	define HASHED_ALPHA_DEFAULT_GRASS 1.0f
#endif

#ifndef HASHED_ALPHA_DEFAULT_TREES
#	define HASHED_ALPHA_DEFAULT_TREES 1.0f
#endif

#ifndef HASHED_ALPHA_DEFAULT_OBJECTS
#	define HASHED_ALPHA_DEFAULT_OBJECTS 1.0f
#endif

#ifndef HASHED_ALPHA_SCALE
#	define HASHED_ALPHA_SCALE 1.0f
#endif

#ifndef HASHED_ALPHA_MIN
#	define HASHED_ALPHA_MIN 0.063f
#endif

#ifndef HASHED_ALPHA_MOTION_STABILIZE
#	define HASHED_ALPHA_MOTION_STABILIZE 100.0f
#endif

#if defined(SHADER_BUS) && SHADER_BUS >= 7
uniform float4 bus_atmos_halpha;
#endif
uniform float4 ssfx_upscaling_setup;
uniform float4 ssfx_timedelta;

#if defined(SHADER_BUS) && SHADER_BUS >= 7
#	define HASHED_ALPHA_MODE       ((bus_atmos_halpha.x > 0.5f) ? (int)clamp(round(bus_atmos_halpha.x - 1.0f), 0.0f, 3.0f) : HASHED_ALPHA_DEFAULT_MODE)
#	define HASHED_ALPHA_DIAL(c, d) ((bus_atmos_halpha.c > 0.5f) ? saturate(bus_atmos_halpha.c - 1.0f) : (d))
#else
#	define HASHED_ALPHA_MODE       HASHED_ALPHA_DEFAULT_MODE
#	define HASHED_ALPHA_DIAL(c, d) (d)
#endif

#define HASHED_ALPHA_GRASS_ON  (HASHED_ALPHA_MODE == 0 || HASHED_ALPHA_MODE == 1)
#define HASHED_ALPHA_TREES_ON  (HASHED_ALPHA_MODE == 0 || HASHED_ALPHA_MODE == 2)
#define HASHED_ALPHA_GRASS_S   (HASHED_ALPHA_GRASS_ON ? HASHED_ALPHA_DIAL(y, HASHED_ALPHA_DEFAULT_GRASS) : 0.0f)
#define HASHED_ALPHA_TREE_S    (HASHED_ALPHA_TREES_ON ? HASHED_ALPHA_DIAL(z, HASHED_ALPHA_DEFAULT_TREES) : 0.0f)
#define HASHED_ALPHA_OBJECT_S  (HASHED_ALPHA_TREES_ON ? HASHED_ALPHA_DIAL(w, HASHED_ALPHA_DEFAULT_OBJECTS) : 0.0f)

float hashed_alpha_hash13(float3 p3)
{
	p3 = frac(p3 * 0.1031f);
	p3 += dot(p3, p3.zyx + 31.32f);
	return frac((p3.x + p3.y) * p3.z);
}

float hashed_alpha_phase()
{
	bool temporal = (ssfx_upscaling_setup.x + ssfx_upscaling_setup.z) > 0.0f;
	return temporal ? frac(fmod(ssfx_timedelta.y, 64.0f) * 0.61803398875f) : 0.0f;
}

float hashed_alpha_aref(float3 pos_view, float4 vel_curr, float4 vel_prev, float strength)
{
	float3 position = mul((float3x3)m_inv_V, pos_view) + eye_position;
	float  speed    = length(ssfx_mv_calc(vel_curr, vel_prev, 0.0f, 0.0f).xy);
	float  phase    = hashed_alpha_phase() * (1.0f - saturate(speed * HASHED_ALPHA_MOTION_STABILIZE));

	float maxDeriv     = max(length(ddx(position)), length(ddy(position)));
	float pixScale     = rcp(max(HASHED_ALPHA_SCALE * maxDeriv, 1.0e-6f));
	float pixScaleLog2 = log2(pixScale);

	float2 pixScales = float2(exp2(floor(pixScaleLog2)), exp2(ceil(pixScaleLog2)));

	float2 alpha = float2(hashed_alpha_hash13(floor(pixScales.x * position)),
	                      hashed_alpha_hash13(floor(pixScales.y * position)));

	float lerpFactor = frac(pixScaleLog2);
	float x = lerp(alpha.x, alpha.y, lerpFactor);

	float a      = max(min(lerpFactor, 1.0f - lerpFactor), 1.0e-6f);
	float rcp_a2 = rcp(2.0f * a * (1.0f - a));

	float3 cases;
	cases.x = x * x * rcp_a2;
	cases.y = (x - 0.5f * a) * rcp(1.0f - a);
	cases.z = 1.0f - ((1.0f - x) * (1.0f - x) * rcp_a2);

	float thresh = (x < (1.0f - a)) ? ((x < a) ? cases.x : cases.y) : cases.z;

	thresh = frac(thresh + phase);

	return lerp(def_aref, clamp(thresh, HASHED_ALPHA_MIN, 1.0f), strength);
}

#define HASHED_AREF_GRASS(I)  hashed_alpha_aref((I).position.xyz, (I).vel_curr, (I).vel_prev, HASHED_ALPHA_GRASS_S)
#define HASHED_AREF_TREE(I)   hashed_alpha_aref((I).position.xyz, (I).vel_curr, (I).vel_prev, HASHED_ALPHA_TREE_S)
#define HASHED_AREF_OBJECT(I) hashed_alpha_aref((I).position.xyz, (I).vel_curr, (I).vel_prev, HASHED_ALPHA_OBJECT_S)
#define GET_AREF(I)           HASHED_AREF_TREE(I)

#endif
