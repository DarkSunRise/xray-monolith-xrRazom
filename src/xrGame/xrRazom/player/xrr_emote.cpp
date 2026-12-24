#include "stdafx.h"
#include "pch_script.h"
#include "xrr_emote.h"
#include "xrr_player_sync.h"
#include "../core/xrr_engine_bridge.h"
#include "../core/xrr_lua_call.h"
#include "../net/xrr_net_manager.h"
#include "../net/xrr_rpc_player_sync.h"
#include "../net/xrr_rpc_world.h"
#include "../sync/xrr_wounded.h"
#include "Actor.h"
#include "ActorEffector.h"
#include "actor_defs.h"
#include "ai_space.h"
#include "CameraLook.h"
#include "Level.h"
#include "PostprocessAnimator.h"
#include "script_engine.h"
#include "UIGameCustom.h"
#include "xr_level_controller.h"

extern bool g_bDisableAllInput;

static const float VIEW_DISTANCE   = 2.5f;
static const float VIEW_YAW_OFFSET = 0.5f;
static const float VIEW_PITCH      = 0.15f;

static const float LOW_VIEW_DROP   = 0.6f;
static const float DROP_RATE       = 4.f;   // share of the remaining drop per second

// The fade is blackest halfway through its 0.5 s, when the glide moves fastest.
static const float GLIDE_TIME      = 0.5f;
static const float IN_HEAD_RADIUS  = 0.35f;
static const int   FADE_EFFECT_ID  = 8800;
static const pcstr FADE_EFFECT     = "camera_effects\\xrr_emote_fade.ppe";

struct EmoteView
{
    bool       on{ false };
    bool       leaving{ false };
    bool       low{ false };
    bool       in_head{ false };
    shared_str base;
    float      old_distance{ 0.f };
    float      glide{ 0.f };    // 0 = at the eyes, 1 = on the orbit
    float      drop{ 0.f };
    float      orbit_yaw{ 0.f };
    float      orbit_pitch{ 0.f };
};
static EmoteView s_view;

static XrrPhasedGesture& local_gesture() { return xrr_player_sync_state().local_gesture; }

static CCameraLook* free_look(CActor* actor)
{
    return static_cast<CCameraLook*>(actor->xrr_cam_free_look());
}

static void notify_view(bool on)
{
    lua_State* L = ai().script_engine().lua();
    if (!L) return;
    lua_pushboolean(L, on);
    xrr_lua_call_safe(L, "xrr_on_emote_view", 1);
}

static bool drives_camera(CActor* actor)
{
    return s_view.on && actor == g_actor && actor->active_cam() == eacFreeLook;
}

// The level's cameras, because the actor's own reach the screen only in first person.
static void play_fade()
{
    if (Level().Cameras().GetPPEffector(EEffectorPPType(FADE_EFFECT_ID))) return;
    CPostprocessAnimator* effect = xr_new<CPostprocessAnimator>(FADE_EFFECT_ID, false);
    effect->Load(FADE_EFFECT);
    Level().Cameras().AddPPEffector(effect);
}

static void enter_view(CActor* actor)
{
    const CCameraBase* eye = actor->cam_FirstEye();
    const float yaw = eye->yaw;

    // Free look, because the body keeps its heading while the player orbits it.
    actor->cam_Set(eacFreeLook);
    CCameraLook* cam = free_look(actor);
    cam->Set(yaw + VIEW_YAW_OFFSET, VIEW_PITCH, 0.f);
    s_view.old_distance = cam->xrr_swap_distance(VIEW_DISTANCE);
    s_view.on = true;
    s_view.leaving = false;
    s_view.in_head = true;
    s_view.glide = 0.f;
    s_view.drop = 0.f;
    play_fade();
    notify_view(true);
}

static void cut_view()
{
    if (!s_view.on) return;
    s_view.on = false;

    CActor* actor = g_pGameLevel ? Actor() : nullptr;
    if (actor)
        free_look(actor)->xrr_swap_distance(s_view.old_distance);
    // Dying has already picked its own camera; going down restores first-person yaw first.
    if (actor && actor->active_cam() == eacFreeLook && actor->g_Alive())
    {
        // Activation copies the orbit's yaw, which would turn the player.
        CCameraBase* eye = actor->cam_FirstEye();
        const float yaw = eye->yaw, pitch = eye->pitch;
        actor->cam_Set(eacFirstEye);
        eye->Set(yaw, pitch, 0.f);
    }
    if (g_pGameLevel)
    {
        Level().Cameras().RemovePPEffector(EEffectorPPType(FADE_EFFECT_ID));
        notify_view(false);
    }
}

bool xrr_emote_playing(const CActor* actor)
{
    return s_view.on && actor == g_actor && local_gesture().plays(s_view.base.c_str());
}

static bool can_start(CActor* actor)
{
    if (!xrr_session_active() || !actor || !actor->g_Alive()) return false;
    if (xrr_emote_playing(actor)) return true;
    return (actor->active_cam() == eacFirstEye || drives_camera(actor))
        && actor->cam_freelook == eflDisabled
        && !actor->m_FPCam
        && !actor->Holder()
        && !actor->IsTalking()
        && !(actor->MovingState() & mcClimb)
        && !xrr_wounded_local()
        && !xrr_wounded_rescue_locks_input(actor);
}

void xrr_emote_start(pcstr base, pcstr sound, bool low)
{
    CActor* actor = g_pGameLevel ? Actor() : nullptr;
    if (!base || !base[0] || !can_start(actor) || local_gesture().plays(base)) return;

    xrr_player_local_gesture_edge(base, xrr_phased_flags(XrrGestureEdge::Enter));
    if (!local_gesture().plays(base)) return;

    xrr_player_send_phased(XrrNetManager::get(), base, XrrGestureEdge::Enter, sound);
    if (sound && sound[0])
        xrr_world_play_sound_at(sound, actor->Position(), actor->ID());

    s_view.base = base;
    s_view.low = low;
    s_view.leaving = false;
    if (!s_view.on)
        enter_view(actor);
}

void xrr_emote_frame()
{
    if (!s_view.on) return;
    CActor* actor = g_pGameLevel ? Actor() : nullptr;
    // A holder runs its own camera, so the glide would never finish.
    if (!actor || !actor->g_Alive() || actor->Holder())
    {
        cut_view();
        return;
    }
    if (xrr_emote_playing(actor)) return;

    if (!s_view.leaving)
    {
        s_view.leaving = true;
        play_fade();
    }
    if (s_view.glide <= 0.f || !drives_camera(actor))
        cut_view();
}

void xrr_emote_reset() { cut_view(); }

float xrr_emote_pivot_drop(CActor* actor)
{
    return drives_camera(actor) ? s_view.drop : 0.f;
}

bool xrr_emote_camera_in_head(CActor* actor)
{
    return drives_camera(actor) && s_view.in_head;
}

void xrr_emote_glide_camera(CActor* actor, float dt)
{
    if (!drives_camera(actor)) return;
    CCameraBase* eye = actor->cam_FirstEye();
    CCameraBase* cam = actor->xrr_cam_free_look();

    s_view.glide += (s_view.leaving ? -dt : dt) / GLIDE_TIME;
    clamp(s_view.glide, 0.f, 1.f);
    const float target_drop = s_view.low ? LOW_VIEW_DROP : 0.f;
    s_view.drop += (target_drop - s_view.drop) * _min(dt * DROP_RATE, 1.f);

    // On the way back the mouse already steers the player, not only the orbit.
    if (s_view.leaving)
    {
        eye->yaw += cam->yaw - s_view.orbit_yaw;
        eye->pitch += cam->pitch - s_view.orbit_pitch;
        clamp(eye->pitch, eye->lim_pitch[0], eye->lim_pitch[1]);
    }
    s_view.orbit_yaw = cam->yaw;
    s_view.orbit_pitch = cam->pitch;

    const float share = s_view.glide * s_view.glide * (3.f - 2.f * s_view.glide);
    if (share < 1.f)
    {
        // Angles, because the orbit may face the eye and two opposite vectors have no middle.
        float eye_yaw, eye_pitch, cam_yaw, cam_pitch;
        eye->vDirection.getHP(eye_yaw, eye_pitch);
        cam->vDirection.getHP(cam_yaw, cam_pitch);
        cam->vDirection.setHP(angle_lerp(eye_yaw, cam_yaw, share),
                              angle_lerp(eye_pitch, cam_pitch, share));
        cam->vNormal.lerp(eye->vNormal, Fvector(cam->vNormal), share);
        cam->vPosition.lerp(eye->vPosition, Fvector(cam->vPosition), share);
    }
    s_view.in_head = cam->vPosition.distance_to(eye->vPosition) < IN_HEAD_RADIUS;
}

void xrr_emote_keypress()
{
    if (!can_start(Actor())) return;
    lua_State* L = ai().script_engine().lua();
    if (L) xrr_lua_call_safe(L, "xrr_open_emote_wheel", 0);
}

bool xrr_emote_takes_key(int action)
{
    if (!xrr_emote_playing(g_actor)) return false;
    if (Device.Paused() || g_bDisableAllInput) return false;
    if (CurrentGameUI() && CurrentGameUI()->TopInputReceiver()) return false;

    switch (action)
    {
    // Movement ends the gesture by itself.
    case kFWD:
    case kBACK:
    case kL_STRAFE:
    case kR_STRAFE:
    case kLEFT:
    case kRIGHT:
    case kUP:
    case kDOWN:
    case kCAM_ZOOM_IN:
    case kCAM_ZOOM_OUT:
    case kPAUSE:
    case kCONSOLE:
    case kEDITOR:
    case kSCREENSHOT:
    case kQUICK_SAVE:
    case kQUICK_LOAD:
    case kXRR_VOICE_PTT:
    case kXRR_CHAT:
    case kXRR_TAG:
    case kXRR_EMOTE:
        return false;
    default:
        break;
    }

    const shared_str base = s_view.base;
    xrr_player_send_phased(XrrNetManager::get(), base.c_str(), XrrGestureEdge::Exit);
    xrr_player_local_gesture_edge(base.c_str(), xrr_phased_flags(XrrGestureEdge::Exit));
    return true;
}
