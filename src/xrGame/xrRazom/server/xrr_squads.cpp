#include "stdafx.h"
#include "pch_script.h"
#include "xrr_server_hooks.h"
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
#include "Level.h"
#include "map_location.h"
#include "map_manager.h"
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

struct Tasks
{
    std::unordered_map<std::string, u64> owners;  // the script module saves them with the world
    u64 scope = 0;
};
XrrPerSession<Tasks> s_tasks;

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

void xrr_squad_relay(XrrUp& up)
{
    if (!xrr_server_ingame()) return xrr_relay(up.host, up.conn, up.raw);
    xr_vector<u8> payload;
    payload.assign(up.raw.begin() + 1, up.raw.end());  // after the type byte
    xrr_squad_send(up.host, up.sender, up.conn, static_cast<XrrMsgType>(up.raw[0]), payload);
}

u64 xrr_squad_task_owner(pcstr task)
{
    // Rewards also use names that are no task, such as "restrictor".
    const auto it = s_tasks->owners.find(task ? task : "");
    return it == s_tasks->owners.end() ? s_tasks->scope : it->second;
}

bool xrr_squad_may_close_task(const XrrUp& up)
{
    if (!xrr_server_ingame()) return true;
    XrrReader rd = up.rd;
    rd.r_u64();  // sender, already known from the connection
    const XrrStrView task = rd.r_str();
    if (!rd.good()) return false;
    const std::string id(task.ptr, task.len);
    if (xrr_squad_shares(up.sender, xrr_squad_task_owner(id.c_str()))) return true;
    Msg("[s3server] task %s of another squad, request ignored", id.c_str());
    return false;
}

u64 xrr_squad_scope()
{
    return s_tasks->scope;
}

bool xrr_squad_in_scope(u64 netid)
{
    return xrr_squad_shares(netid, s_tasks->scope);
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

// Server: a decimal netid, "0" for the world.
static void squad_set_task_owner(XrrSquadFacade*, pcstr task, pcstr netid)
{
    if (xrr_server_ingame() && task && netid) s_tasks->owners[task] = xrr_str_to_u64(netid);
}

static void squad_set_scope(XrrSquadFacade*, pcstr netid)
{
    if (xrr_server_ingame() && netid) s_tasks->scope = xrr_str_to_u64(netid);
}

// Client: is another player's ping or followed target on this player's map.
static bool has_point(pcstr netid, u8 kind)
{
    return g_pGameLevel && netid && Level().MapManager().GetPointLocation(kind, xrr_str_to_u64(netid));
}
static bool squad_shows_ping(XrrSquadFacade*, pcstr netid) { return has_point(netid, CPointMapLocation::ePing); }
static bool squad_shows_target(XrrSquadFacade*, pcstr netid) { return has_point(netid, CPointMapLocation::eFocus); }

void xrr_squad_script_register(lua_State* L)
{
    module(L)
    [
        class_<XrrSquadFacade>("XrrSquadType")
            .def("Load",     &squad_load)
            .def("SetMates", &squad_set_mates)
            .def("SetTaskOwner", &squad_set_task_owner)
            .def("SetScope",     &squad_set_scope)
            .def("ShowsPing",    &squad_shows_ping)
            .def("ShowsTarget",  &squad_shows_target),
        def("XrrSquad", &lua_XrrSquad)
    ];
}
