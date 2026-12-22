#include "stdafx.h"
#include "xrr_server_hooks.h"
#include "xrr_travel_gates.h"
#include "../core/xrr_id_space.h"
#include "../core/xrr_lifetime.h"
#include "../net/xrr_net_manager.h"
#include "../player/xrr_player_manager.h"
#include <algorithm>

// Players whose characters are still on their way from another map. Other
// HELLOs go on while the coordinator moves equipment and ownership.
struct ParkedHello
{
    XrrRawMessage hello;
    u64           peer = 0;
    xr_string     nickname;
};
static XrrPerSession<xr_vector<ParkedHello>> s_parked;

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
                            bool exact_nickname)
{
    const HSteamNetConnection conn = hello.sender;
    const auto refuse = [&](pcstr reason)
    {
        mgr.queue_join_notice(nickname.c_str(), "reject", reason);
        SteamNetworkingSockets()->CloseConnection(conn, 0, reason, false);
        return false;
    };
    const XrrPlayerManager& players = *mgr.get_player_manager();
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

bool xrr_server_take_parked_hello(XrrRawMessage& hello)
{
    xr_vector<ParkedHello>& parked = *s_parked;
    const auto ready = std::find_if(parked.begin(), parked.end(), [](const ParkedHello& p)
        { return !xrr_travel_gates().waiting(p.nickname.c_str(), p.peer); });
    if (ready == parked.end()) return false;
    // Normal admission runs again. Timeout and cancellation still fail the gate.
    Msg("[s3travel] destination HELLO rechecking admission");
    hello = std::move(ready->hello);
    parked.erase(ready);
    return true;
}

void xrr_server_drop_parked_hello(HSteamNetConnection conn)
{
    xr_vector<ParkedHello>& parked = *s_parked;
    parked.erase(std::remove_if(parked.begin(), parked.end(),
                                [conn](const ParkedHello& p) { return p.hello.sender == conn; }), parked.end());
}
