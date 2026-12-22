#pragma once
#include "../core/xrr_server_mode.h"
#include "../net/xrr_net_rpc.h"

// Every call that upstream files make into the dedicated server. Keep the
// bodies in this folder, so an upstream merge only has to place these calls.

struct lua_State;
struct XrrUp;
struct XrrHost;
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

// Squads. Without -s3_ingame everybody on the map is one party, as upstream has it.
bool xrr_squad_shares(u64 first, u64 second);  // server: may one see the other's marks, pings and target
bool xrr_squad_mate(u64 netid);                // client: show this player's name and position
// To the owner's squadmates, except one connection.
bool xrr_squad_send(XrrHost& host, u64 owner, HSteamNetConnection except, XrrMsgType type, const xr_vector<u8>& payload);
void xrr_squad_relay(XrrUp& up);

// Tasks. One belongs to the player who took it, like a mark. 0 is the world's, for everybody.
u64  xrr_squad_task_owner(pcstr task);
bool xrr_squad_may_close_task(const XrrUp& up);  // server: a peer completes, fails or cancels it
// Whose task the server's scripts work on now. Bounds turn-ins, rewards and news.
u64  xrr_squad_scope();
bool xrr_squad_in_scope(u64 netid);
// Lua: XrrSquad().
void xrr_squad_script_register(lua_State* L);

// Lua: XrrTravel().
void xrr_travel_script_register(lua_State* L);
