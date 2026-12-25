#include "stdafx.h"
#include "pch_script.h"
#include "xrr_server_hooks.h"
#include "xrr_squad_journal.h"
#include "xrr_squad_progress.h"
#include "../core/xrr_buf.h"
#include "../core/xrr_lifetime.h"
#include "../core/xrr_lua_call.h"
#include "../core/xrr_roles.h"
#include "../core/xrr_settings.h"
#include "../net/xrr_dispatch_ctx.h"
#include "../net/xrr_net_manager.h"
#include "../net/xrr_send.h"
#include "../player/xrr_player_manager.h"
#include "../sync/xrr_map_mark_sync.h"
#include "../sync/xrr_relation_sync.h"
#include "GameTaskManager.h"
#include "Actor.h"
#include "Level.h"
#include "map_location.h"
#include "map_manager.h"
#include "ai_space.h"
#include "alife_simulator.h"
#include "alife_registry_container.h"
#include "relation_registry.h"
#include <set>
#include <sstream>
#include <string>
#include <unordered_map>
#include <unordered_set>

using namespace luabind;

// Who plays together. The coordinator owns the membership. A server holds a
// copy for all players, also those on other maps, because a map mark outlives
// its author's visit. A client only knows its own squadmates.
namespace {
using Members = std::unordered_map<u64, u32>;  // netid -> squad
XrrPerSession<Members>                 s_members;
XrrPerSession<std::unordered_set<u64>> s_mates;

u32 squad_of(const Members& members, u64 netid)
{
    const auto it = members.find(netid);
    return it == members.end() ? 0 : it->second;
}

bool same_squad(const Members& members, u64 first, u64 second)
{
    const u32 squad = squad_of(members, first);
    return first == second || (squad && squad == squad_of(members, second));
}

// Everything that the join bulk filters by squad, plus the pings of players
// who are strangers from now on.
void resync(XrrHost& host, const Members& before, const XrrPlayerManager::PeerInfo& peer)
{
    xrr_map_mark_send_snapshot(peer.conn);
    xrr_map_focus_send_join(peer.conn);
    for (const auto& other : before)
    {
        if (!same_squad(before, peer.netid, other.first) || xrr_squad_shares(peer.netid, other.first)) continue;
        XrrWriter writer;
        writer.w_u8(1);  // REMOVE, see xrr_tag_sync.cpp
        writer.w_u64(other.first);
        xrr_send_to(host, peer.netid, XrrMsgType::PLAYER_TAG, writer.buf);
    }
}
} // namespace

bool xrr_squad_shares(u64 first, u64 second)
{
    // 0 is the host. What the world itself marks is for everybody.
    return !xrr_server_ingame() || !first || !second || same_squad(*s_members, first, second);
}

xr_vector<u64> xrr_squad_members(u64 netid)
{
    xr_vector<u64> result(1, netid);
    const u32 squad = squad_of(*s_members, netid);
    if (squad)
        for (const auto& member : *s_members)
            if (member.second == squad && member.first != netid) result.push_back(member.first);
    return result;
}

bool xrr_squad_mate(u64 netid)
{
    return !xrr_client_ingame() || s_mates->count(netid);
}

bool xrr_squad_send(XrrHost& host, u64 owner, HSteamNetConnection except, XrrMsgType type, const xr_vector<u8>& payload)
{
    if (!xrr_server_ingame() || !owner) return xrr_send_except(host, except, type, payload);
    const auto& players = *host.net.get_player_manager();
    // A copy: a failed send may close its peer.
    const xr_vector<HSteamNetConnection> conns = host.net.ready_conns(except, xrr_msg_reach(type));
    bool ok = true;
    for (HSteamNetConnection conn : conns)
        if (xrr_squad_shares(players.netid_by_conn(conn), owner))
            ok = xrr_send_to_conn(conn, type, payload) && ok;
    return ok;
}

bool xrr_squad_send_any(XrrMsgType type, const xr_vector<u8>& payload, HSteamNetConnection originator)
{
    XrrHost* host = xrr_host();
    return host ? xrr_squad_send(*host, xrr_squad_scope(), originator, type, payload)
                : xrr_send_any(type, payload, originator);
}

void xrr_squad_relay(XrrUp& up)
{
    if (!xrr_server_ingame()) return xrr_relay(up.host, up.conn, up.raw);
    xr_vector<u8> payload;
    payload.assign(up.raw.begin() + 1, up.raw.end());  // after the type byte
    xrr_squad_send(up.host, up.sender, up.conn, static_cast<XrrMsgType>(up.raw[0]), payload);
}

// Lua: XrrSquad().
struct XrrSquadFacade {};
static XrrSquadFacade s_facade;
static XrrSquadFacade* lua_XrrSquad() { return &s_facade; }

// Server: "netid squad" pairs, replacing the whole membership.
static bool squad_load(XrrSquadFacade*, pcstr text)
{
    XrrHost* host = xrr_host();
    if (!xrr_server_ingame() || !host || !text) return false;
    Members after;
    std::istringstream in(text);
    u64 netid;
    u32 squad;
    while (in >> netid >> squad)
        if (!netid || !squad || !after.emplace(netid, squad).second) return false;
    if (!in.eof()) return false;

    const XrrSquadSeen seen = xrr_squad_seen(*host);
    const Members before = std::move(*s_members);
    *s_members = std::move(after);
    std::set<u32> changed;
    auto compare = [&](const Members& from, const Members& to)
    {
        for (const auto& member : from)
            if (squad_of(to, member.first) != member.second) changed.insert(member.second);
    };
    compare(before, *s_members);
    compare(*s_members, before);
    // Copies: a failed send may close its peer.
    const auto peers = host->net.get_player_manager()->peers();
    for (const auto& peer : peers)
        if (!peer.departing && peer.ready() &&
            (changed.count(squad_of(before, peer.netid)) || changed.count(squad_of(*s_members, peer.netid))))
            resync(*host, before, peer);
    xrr_squad_send_changes(*host, seen);
    return true;
}

// Client: its squadmates as "netid netid".
static void squad_set_mates(XrrSquadFacade*, pcstr text)
{
    if (!xrr_client_ingame()) return;
    s_mates->clear();
    std::istringstream in(text ? text : "");
    u64 netid;
    while (in >> netid) s_mates->insert(netid);
    XrrNetManager* mgr = XrrNetManager::get();
    if (mgr && xrr_setting(XRR_SET_SHOW_MARKS))
    {
        // Acts only on an edge, and then places a spot for every squadmate.
        mgr->set_draw_player_marks(false);
        mgr->set_draw_player_marks(true);
    }
}

// Server: whose journal is in place, a decimal netid and its list of tasks. "0" is the world.
static void squad_set_scope(XrrSquadFacade*, pcstr netid, u32 journal)
{
    if (xrr_server_ingame() && netid) xrr_squad_set_scope(xrr_str_to_u64(netid), static_cast<u16>(journal));
}

static void squad_move_task(XrrSquadFacade*, pcstr task, u32 from, u32 to)
{
    if (xrr_server_ingame() && task) xrr_squad_move_task(task, static_cast<u16>(from), static_cast<u16>(to));
}

// Server: looks at the tasks in place. The engine itself only looks at the world's.
static void squad_update_tasks(XrrSquadFacade*)
{
    if (xrr_server_ingame()) Level().GameTaskManager().UpdateTasks();
}

static pcstr squad_save_progress(XrrSquadFacade*)
{
    static std::string text;  // luabind copies it
    text = xrr_squad_save_progress();
    return text.c_str();
}
static void squad_load_progress(XrrSquadFacade*, pcstr text) { xrr_squad_load_progress(text); }

// Server: what a squadmate earned for this player on another map.
static bool squad_change_goodwill(XrrSquadFacade*, pcstr netid, pcstr community, s32 value, bool is_delta)
{
    XrrHost* host = xrr_host();
    return xrr_server_ingame() && host && netid && community &&
           xrr_change_player_goodwill(*host, xrr_str_to_u64(netid), community, value, is_delta);
}

static void squad_hear_info(XrrSquadFacade*, pcstr netid, pcstr info, bool known)
{
    XrrHost* host = xrr_host();
    if (xrr_server_ingame() && host && netid && info) xrr_squad_hear_info(*host, xrr_str_to_u64(netid), info, known);
}

// Server: see xrr_squad_know_spots.
static void squad_know_spots(XrrSquadFacade*, pcstr netid, u32 id, bool known)
{
    XrrHost* host = xrr_host();
    if (xrr_server_ingame() && host && netid) xrr_squad_know_spots(*host, xrr_str_to_u64(netid), id, known);
}

// Client: is another player's ping or followed target on this player's map.
static bool has_point(pcstr netid, u8 kind)
{
    return g_pGameLevel && netid && Level().MapManager().GetPointLocation(kind, xrr_str_to_u64(netid));
}
static bool squad_shows_ping(XrrSquadFacade*, pcstr netid) { return has_point(netid, CPointMapLocation::ePing); }
static bool squad_shows_target(XrrSquadFacade*, pcstr netid) { return has_point(netid, CPointMapLocation::eFocus); }

void xrr_server_forget_relations(u16 avatar)
{
    if (!xrr_server_ingame()) return;
    auto& registry = ai().alife().registry(static_cast<CRelationRegistry*>(nullptr));
    for (const auto& it : registry.objects())
        registry.object(it.first)->personal.erase(avatar);
}

bool xrr_somebody_may_help()
{
    if (!xrr_client_ingame()) return true;
    constexpr float REACH = 100.f;  // m, somebody runs that far while the wounded one bleeds
    XrrNetManager* mgr = XrrNetManager::get();
    if (!mgr || !g_actor) return false;
    for (const auto& it : mgr->dummies().netid_to_id())
    {
        const CEntityAlive* other = smart_cast<CEntityAlive*>(Level().Objects.net_Find(it.second));
        if (other && other->g_Alive() && other->Position().distance_to_sqr(g_actor->Position()) < _sqr(REACH)) return true;
    }
    return false;
}

void xrr_squad_script_register(lua_State* L)
{
    module(L)
    [
        class_<XrrSquadFacade>("XrrSquadType")
            .def("Load",     &squad_load)
            .def("SetMates", &squad_set_mates)
            .def("SetScope",     &squad_set_scope)
            .def("MoveTask",     &squad_move_task)
            .def("UpdateTasks",  &squad_update_tasks)
            .def("SaveProgress", &squad_save_progress)
            .def("LoadProgress", &squad_load_progress)
            .def("ChangeGoodwill", &squad_change_goodwill)
            .def("HearInfo",     &squad_hear_info)
            .def("KnowSpots",    &squad_know_spots)
            .def("ShowsPing",    &squad_shows_ping)
            .def("ShowsTarget",  &squad_shows_target),
        def("XrrSquad", &lua_XrrSquad)
    ];
}
