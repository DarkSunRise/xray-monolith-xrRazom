#include "stdafx.h"
#include "pch_script.h"
#include "xrr_account.h"
#include "xrr_server_hooks.h"
#include "xrr_travel_gates.h"
#include "../core/xrr_id_space.h"
#include "../core/xrr_lifetime.h"
#include "../core/xrr_lua_call.h"
#include "../net/xrr_net_manager.h"
#include "../player/xrr_player_manager.h"
#include "ai_space.h"
#include "script_engine.h"
#include <algorithm>
#include <cstring>
#include <utility>

// HELLOs that wait. In a test world only for characters on their way from
// another map. In a lasting world every login waits for the coordinator, which
// checks the account and knows the map where the character is.
struct ParkedHello
{
    XrrRawMessage hello;
    u64           peer = 0;
    xr_string     nickname;
    u32           deadline = 0;       // logins only
    bool          returning = false;  // until the old connection of this player is gone
    bool          approved = false;
};
static XrrPerSession<xr_vector<ParkedHello>> s_parked;
// The login that is being answered again after its approval. Good for this very
// character only: the connection can send another HELLO at any time.
struct ApprovedLogin
{
    HSteamNetConnection conn = k_HSteamNetConnection_Invalid;
    u64                 peer = 0;
    xr_string           nickname;
};
static ApprovedLogin s_approved;
// Longer than the start of a map that nobody was on.
static constexpr u32 LOGIN_TIMEOUT_MS = 180000;
static constexpr u32 PARKED_MAX = 2 * S3_SERVER_PEERS;

static bool is_parked(HSteamNetConnection conn)
{
    for (const ParkedHello& parked : *s_parked)
        if (parked.hello.sender == conn) return true;
    return false;
}

static void park_login(const XrrRawMessage& hello, u64 peer, const xr_string& nickname, const xr_string& account)
{
    const HSteamNetConnection conn = hello.sender;
    // One character per connection.
    if (is_parked(conn) || XrrNetManager::get()->get_player_manager()->netid_by_conn(conn)) return;
    if (s_parked->size() >= PARKED_MAX)
    {
        SteamNetworkingSockets()->CloseConnection(conn, 0, "st_s3_login_timeout", false);
        return;
    }
    if (!peer || !xrr_account_key_valid(account))
    {
        SteamNetworkingSockets()->CloseConnection(conn, 0, "st_s3_login_client", false);
        return;
    }
    // The name stays with the character, so nobody may take the default one.
    if (!xrr_travel_valid_name(nickname.c_str()) || 0 == _stricmp(nickname.c_str(), "Player"))
    {
        SteamNetworkingSockets()->CloseConnection(conn, 0, "st_s3_login_name", false);
        return;
    }
    ParkedHello login{ hello, peer, nickname };
    login.deadline = GetTickCount() + LOGIN_TIMEOUT_MS;
    s_parked->push_back(std::move(login));
    Msg("[s3online] login waiting conn=%u parked=%u", conn, u32(s_parked->size()));
    lua_State* L = ai().script_engine().lua();
    xrr_lua_push_u64_str(L, conn);
    xrr_lua_push_u64_str(L, peer);
    lua_pushstring(L, nickname.c_str());
    lua_pushstring(L, account.c_str());
    xrr_lua_call_safe(L, "OnS3Login", 4);
}

bool xrr_server_hold_returning(const XrrRawMessage& hello, u64 peer)
{
    if (!xrr_server_online()) return false;
    const HSteamNetConnection current = XrrNetManager::get()->get_player_manager()->conn_by_netid(peer);
    if (hello.sender == current || is_parked(hello.sender)) return true;
    // One for each player. Nobody has checked its key yet.
    const auto older = std::find_if(s_parked->begin(), s_parked->end(),
                                    [peer](const ParkedHello& p) { return p.returning && p.peer == peer; });
    if (older != s_parked->end())
    {
        SteamNetworkingSockets()->CloseConnection(older->hello.sender, 0, "ui_xrr_duplicate_identity", false);
        s_parked->erase(older);
    }
    ParkedHello waiting{ hello, peer };
    waiting.deadline = GetTickCount() + LOGIN_TIMEOUT_MS;
    waiting.returning = true;
    s_parked->push_back(std::move(waiting));
    Msg("[s3online] a returning player waits for the old connection");
    return true;
}

bool xrr_server_answer_login(u64 conn, pcstr verdict)
{
    for (auto it = s_parked->begin(); it != s_parked->end(); ++it)
    {
        if (it->hello.sender != conn || it->returning) continue;
        if (!std::strcmp(verdict, "open"))
        {
            if (!xrr_travel_gates().open(XrrNetManager::get()->peer_db(), it->nickname.c_str(), it->peer)) return false;
            it->approved = true;
            return true;
        }
        s_parked->erase(it);
        SteamNetworkingSockets()->CloseConnection(HSteamNetConnection(conn), 0, verdict, false);
        return true;
    }
    return false;
}

static bool id_space_admits(const XrrNetManager& mgr, const XrrPlayerManager& players)
{
    // Reserve room for grants still in flight and one more grant per player.
    // HELLO can run before previous joiners have entered the world.
    u32 pending = 1;
    for (const auto& peer : players.peers())
        if (!xrr::idspace::host_has_lease(peer.netid))
            ++pending;
    const u32 total = u32(players.peers().size()) + 1;
    const u32 required = (pending + total) * xrr::idspace::host_lease_size();
    const u32 available = xrr::idspace::host_available_ids();
    const int cap = mgr.max_players();
    Msg("[s3server] admission players=%u cap=%d available_ids=%u required_ids=%u",
        total, cap, available, required);
    if (total > S3_SERVER_PEERS || available < required)
        return false;
    return true;
}

bool xrr_server_admit_hello(XrrNetManager& mgr, const XrrRawMessage& hello, u64 peer, const xr_string& nickname,
                            bool exact_nickname, const xr_string& account)
{
    const HSteamNetConnection conn = hello.sender;
    const auto refuse = [&](pcstr reason)
    {
        mgr.queue_join_notice(nickname.c_str(), "reject", reason);
        SteamNetworkingSockets()->CloseConnection(conn, 0, reason, false);
        return false;
    };
    // Before the limits of this map: the character may be on another one.
    const ApprovedLogin approved = std::exchange(s_approved, ApprovedLogin());
    if (xrr_server_online() && (approved.conn != conn || approved.peer != peer || approved.nickname != nickname))
    {
        park_login(hello, peer, exact_nickname ? nickname : xr_string(), account);
        return false;
    }
    const XrrPlayerManager& players = *mgr.get_player_manager();
    const int cap = mgr.max_players();
    if (cap > 0 && int(players.peers().size()) >= cap) return refuse("ui_xrr_session_full");
    if (!id_space_admits(mgr, players)) return refuse("ui_xrr_session_full");
    if (!xrr_server_can_admit_character(mgr.peer_db(), nickname.c_str(), players))
    {
        Msg("[s3server] HELLO rejected: all %u character profiles saved or reserved", XrrPeerDb::profile_limit);
        return refuse("ui_xrr_session_full");
    }
    if (!xrr_server_travel()) return true;

    // Transport can arrive while SQL still owns the character on the other
    // map. Do not create a peer, mint IDs, or send a world cut until open.
    XrrTravelGates& gates = xrr_travel_gates();
    if (xrr_server_ingame() && exact_nickname && gates.waiting(nickname.c_str(), peer))
    {
        for (const ParkedHello& parked : *s_parked)
        {
            if (parked.hello.sender == conn) return false;
            if (parked.peer != peer) continue;
            SteamNetworkingSockets()->CloseConnection(conn, 0, "ui_xrr_duplicate_identity", false);
            return false;
        }
        s_parked->push_back({ hello, peer, nickname });
        Msg("[s3travel] destination HELLO waiting for ownership parked=%u", u32(s_parked->size()));
        return false;
    }
    // PeerDb::ensure() replaces the recorded netid. Check the coordinator's permission first.
    if (!exact_nickname || !gates.admit(mgr.peer_db(), nickname.c_str(), peer))
    {
        Msg("[s3travel] HELLO refused");
        SteamNetworkingSockets()->CloseConnection(conn, 0, "ui_xrr_nickname_taken", false);
        return false;
    }
    return true;
}

static bool is_ready(const ParkedHello& parked)
{
    if (parked.returning)
        return XrrNetManager::get()->get_player_manager()->conn_by_netid(parked.peer) == k_HSteamNetConnection_Invalid;
    if (xrr_server_online()) return parked.approved;
    return !xrr_travel_gates().waiting(parked.nickname.c_str(), parked.peer);
}

bool xrr_server_take_parked_hello(XrrRawMessage& hello)
{
    xr_vector<ParkedHello>& parked = *s_parked;
    const auto late = std::find_if(parked.begin(), parked.end(), [](const ParkedHello& p)
        { return p.deadline && !p.approved && s32(p.deadline - GetTickCount()) <= 0; });
    if (late != parked.end())
    {
        const HSteamNetConnection conn = late->hello.sender;
        parked.erase(late);
        SteamNetworkingSockets()->CloseConnection(conn, 0, "st_s3_login_timeout", false);
    }
    const auto ready = std::find_if(parked.begin(), parked.end(), is_ready);
    if (ready == parked.end()) return false;
    // Normal admission runs again. Timeout and cancellation still fail the gate.
    Msg("[s3travel] destination HELLO rechecking admission");
    hello = std::move(ready->hello);
    s_approved = ready->approved ? ApprovedLogin{ hello.sender, ready->peer, ready->nickname } : ApprovedLogin();
    parked.erase(ready);
    return true;
}

void xrr_server_drop_parked_hello(HSteamNetConnection conn)
{
    xr_vector<ParkedHello>& parked = *s_parked;
    parked.erase(std::remove_if(parked.begin(), parked.end(),
                                [conn](const ParkedHello& p) { return p.hello.sender == conn; }), parked.end());
}
