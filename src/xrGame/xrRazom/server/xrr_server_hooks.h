#pragma once
#include "../core/xrr_server_mode.h"
#include "../net/xrr_net_rpc.h"

// Every call that upstream files make into the dedicated server. Keep the
// bodies in this folder, so an upstream merge only has to place these calls.

struct lua_State;
struct XrrUp;
class XrrNetManager;

// Handshake. False when the HELLO was refused, or parked until the character
// it names has arrived from another map.
bool xrr_server_admit_hello(XrrNetManager& mgr, const XrrRawMessage& hello, u64 peer, const xr_string& nickname,
                            bool exact_nickname);
bool xrr_server_take_parked_hello(XrrRawMessage& hello);
void xrr_server_drop_parked_hello(HSteamNetConnection conn);
// After the peer's last report was applied and its avatar released.
void xrr_server_on_goodbye(lua_State* L, u64 netid, HSteamNetConnection conn);

// Host tick.
void xrr_server_poll_idle(const XrrNetManager& mgr);

// Dispatch. Moves waiting joins, and all that follows from the same senders,
// behind other connections' regular traffic.
void xrr_server_hold_joins(xr_vector<XrrRawMessage>& deferred, xr_vector<XrrRawMessage>& msgs, u8 join_type);

struct XrrServerPose
{
    u64     netid;
    u16     mask;
    Fvector pos;
    u8      flags, slot;
    u32     mstate;
};
void xrr_server_relay_pose(XrrUp& up, const XrrServerPose& sample, const xr_vector<u8>& relay);

// Lua: XrrTravel().
void xrr_travel_script_register(lua_State* L);
