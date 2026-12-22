#include "stdafx.h"
#include "pch_script.h"
#include "xrr_account.h"
#include "xrr_server_hooks.h"
#include "xrr_travel_gates.h"
#include "../core/xrr_engine_bridge.h"
#include "../core/xrr_lua_call.h"
#include "../net/xrr_host_transition.h"
#include "../net/xrr_net_manager.h"
#include "../net/xrr_dispatch_ctx.h"
#include "../player/xrr_peer_avatar.h"
#include "../player/xrr_peer_proxy.h"
#include "../player/xrr_player_manager.h"
#include "../sync/xrr_wounded.h"
#include "Level.h"
#include "ai_space.h"
#include "alife_simulator.h"
#include "alife_object_registry.h"
#include "alife_graph_registry.h"
#include "game_graph.h"
#include "space_restrictor.h"
#include "xrServer_Objects_ALife.h"
#include <charconv>

using namespace luabind;

// Lua view of character travel. Inert unless the server runs with -s3_travel.
struct XrrTravelFacade {};
static XrrTravelFacade s_travel;
static XrrTravelFacade* lua_XrrTravel() { return &s_travel; }

static bool travel_command(XrrTravelFacade*, pcstr command, pcstr nickname, pcstr identity)
{
    if (!xrr_server_travel() || !xrr_host() || !identity || !*identity) return false;
    // Keep the full 64-bit LAN identity out of lua_Number. A parse error must
    // never turn into the explicit "0" used for first contact.
    u64 netid = 0;
    const char* end = identity + std::strlen(identity);
    auto parsed = std::from_chars(identity, end, netid);
    if (parsed.ec != std::errc{} || parsed.ptr != end || (identity[0] == '0' && identity[1])) return false;
    XrrNetManager* mgr = XrrNetManager::get();
    return xrr_travel_gates().command(command, nickname, netid, mgr->peer_db(), *mgr->get_player_manager(),
                                      mgr->max_players());
}

static void travel_keep_level(XrrTravelFacade*)
{
    if (xrr_server_travel()) xrr_keep_level();
}

static bool travel_login(XrrTravelFacade*, pcstr connection, pcstr verdict)
{
    return xrr_server_online() && xrr_host() && xrr_server_answer_login(xrr_str_to_u64(connection), verdict);
}

// SCRIPT_EVENT stamps the sender from the socket. Pin that same connection
// through the delayed position check, coordinator grant and orderly goodbye.
static pcstr travel_connection(XrrTravelFacade*, pcstr sender)
{
    if (!xrr_server_ingame() || !xrr_host()) return "";
    const u64 id = xrr_str_to_u64(sender);
    auto* players = XrrNetManager::get()->get_player_manager();
    const auto conn = players->conn_by_netid(id);
    if (!id || conn == k_HSteamNetConnection_Invalid || players->netid_by_conn(conn) != id) return "";
    static char buf[16];
    snprintf(buf, sizeof(buf), "%u", u32(conn));
    return buf;
}

// The live avatar of a player who may leave this map now, or null.
static const CXrrPeerAvatar* traveller(pcstr sender, pcstr connection, Fvector& reported)
{
    if (!xrr_server_ingame() || !xrr_host() || !g_pGameLevel || !xrr_host_transition().settled()) return nullptr;
    auto* mgr = XrrNetManager::get();
    auto* players = mgr->get_player_manager();
    const u64 id = xrr_str_to_u64(sender);
    const auto conn = players->conn_by_netid(id);
    if (!id || conn == k_HSteamNetConnection_Invalid || conn != xrr_str_to_u64(connection) ||
        players->netid_by_conn(conn) != id || !players->is_live(id) || players->discards_reports(id))
        return nullptr;
    const auto* pd = mgr->peer_db().find(players->peer_nickname(id).c_str());
    if (!pd || !pd->connected || pd->netid != id || !pd->has_character || pd->fresh_character ||
        !(pd->health >= 0.01f) || pd->inventory.empty() || xrr_wounded_is_netid(id)) return nullptr;

    const auto* pose = players->peer_pose(id); // null for a departing player
    const u16 avatar_id = mgr->dummies().avatar_id(id);
    if (!pose || !pose->valid || GetTickCount() - pose->time_ms > 2000 ||
        avatar_id == u16(-1) || mgr->dummies().peer_netid(avatar_id) != id) return nullptr;
    auto* avatar = smart_cast<CXrrPeerAvatar*>(Level().Objects.net_Find(avatar_id));
    if (!avatar || avatar->getDestroy() || !avatar->g_Alive() || avatar->Holder() ||
        !_valid(avatar->Position()) || !_valid(pose->pos)) return nullptr;
    reported = pose->pos;
    return avatar;
}

static bool travel_ready(XrrTravelFacade*, pcstr sender, pcstr connection)
{
    Fvector reported;
    return traveller(sender, connection, reported) != nullptr;
}

static bool travel_allowed(XrrTravelFacade*, pcstr sender, pcstr connection, u32 zone_id)
{
    Fvector reported;
    const CXrrPeerAvatar* avatar = traveller(sender, connection, reported);
    if (!avatar || zone_id >= 0xFFFFu) return false;
    auto* zone = smart_cast<CSpaceRestrictor*>(Level().Objects.net_Find(u16(zone_id)));
    if (!zone || zone->getDestroy()) return false;
    // Both the latest received pose and the actual host-side avatar must be
    // in the server's trigger. The request contains neither a zone nor a pose.
    Fsphere sphere;
    sphere.R = EPS_L;
    sphere.P = avatar->Position();
    if (!zone->inside(sphere)) return false;
    sphere.P = reported;
    return zone->inside(sphere);
}

void xrr_server_on_level_request(XrrUp& up, u16 gvid, const Fvector& pos)
{
    // Wire-controlled gvid: vertex() does not bounds-check.
    if (!_valid(pos) || !ai().game_graph().valid_vertex_id(gvid)) return;
    const auto level = ai().game_graph().vertex(gvid)->level_id();
    char sender[24], connection[16];
    snprintf(sender, sizeof(sender), "%llu", up.sender);
    snprintf(connection, sizeof(connection), "%u", u32(up.conn));
    lua_pushstring(up.L, sender);
    lua_pushstring(up.L, connection);
    lua_pushstring(up.L, *ai().game_graph().header().level(level).name());
    lua_pushnumber(up.L, pos.x);
    lua_pushnumber(up.L, pos.y);
    lua_pushnumber(up.L, pos.z);
    xrr_lua_call_safe(up.L, "OnS3LevelRequest", 6);
}

// Where the native transition nearest to a point on this map would put a player
// on the other one, as "x y z". Empty when there is none.
static pcstr travel_arrival(XrrTravelFacade*, float x, float y, float z, pcstr destination)
{
    static string128 buf;
    buf[0] = 0;
    if (!xrr_server_ingame() || !destination || !*destination || !g_pGameLevel || !ai().get_alife()) return buf;
    const Fvector from = Fvector().set(x, y, z);
    const auto level = ai().alife().graph().level().level_id();
    const CSE_ALifeLevelChanger* best = nullptr;
    for (const auto& entry : ai().alife().objects().objects())
    {
        const auto* changer = smart_cast<const CSE_ALifeLevelChanger*>(entry.second);
        if (!changer || xr_strcmp(*changer->m_caLevelToChange, destination) ||
            !ai().game_graph().valid_vertex_id(changer->m_tGraphID) ||
            ai().game_graph().vertex(changer->m_tGraphID)->level_id() != level) continue;
        if (!best || from.distance_to_sqr(changer->o_Position) < from.distance_to_sqr(best->o_Position))
            best = changer;
    }
    if (best && _valid(best->m_tNextPosition))
        xr_sprintf(buf, "%.3f %.3f %.3f", VPUSH(best->m_tNextPosition));
    return buf;
}

void xrr_travel_script_register(lua_State* L)
{
    module(L)
    [
        class_<XrrTravelFacade>("XrrTravelType")
            .def("Command",    &travel_command)
            .def("KeepLevel",  &travel_keep_level)
            .def("Login",      &travel_login)
            .def("Connection", &travel_connection)
            .def("Ready",      &travel_ready)
            .def("Allowed",    &travel_allowed)
            .def("Arrival",    &travel_arrival),
        def("XrrTravel", &lua_XrrTravel)
    ];
}
