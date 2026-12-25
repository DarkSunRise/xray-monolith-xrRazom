#pragma once
#include "../core/xrr_server_mode.h"
#include "../net/xrr_net_rpc.h"

// Every call that upstream files make into the dedicated server. Keep the
// bodies in this folder, so an upstream merge only has to place these calls.

struct lua_State;
struct XrrUp;
struct XrrHost;
struct XrrReader;
struct XrrWriter;
class XrrNetManager;
class CInventoryOwner;

// Handshake. False when the HELLO was refused, or parked until the coordinator
// has answered or the character it names has arrived from another map.
bool xrr_server_admit_hello(XrrNetManager& mgr, const XrrRawMessage& hello, u64 peer, const xr_string& nickname,
                            bool exact_nickname, const xr_string& account);
// A player whose lost connection is still being cleared. True when it will be answered later.
bool xrr_server_hold_returning(const XrrRawMessage& hello, u64 peer);
// The secret of an account, at the end of the HELLO. Only with -s3_online on both sides.
void      xrr_client_write_account(XrrWriter& writer);
xr_string xrr_server_read_account(XrrReader& reader);
bool xrr_server_take_parked_hello(XrrRawMessage& hello);
void xrr_server_drop_parked_hello(HSteamNetConnection conn);
// After the peer's last report was applied and its avatar released.
void xrr_server_on_goodbye(lua_State* L, u64 netid, HSteamNetConnection conn);

// The game takes one player to another map without an exit: a guide, fast travel, a door.
void xrr_server_on_level_request(XrrUp& up, u16 gvid, const Fvector& pos);

// Somebody starts a talk by themselves. True when the server has asked a player to answer.
bool xrr_server_invites_to_talk(u16 npc, bool may_leave);

// What everybody thinks of the avatar that had this id before.
void xrr_server_forget_relations(u16 avatar);

// Client: lies down wounded only when another player is near. In a lasting world most are alone when they die.
bool xrr_somebody_may_help();

// Client, after the session has ended. True when the server only sent it to another map.
bool xrr_client_on_lost(pcstr reason);

// Before the roster is saved. One item belongs to one character.
void xrr_server_settle_items(XrrNetManager& mgr);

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

// Trust. False when no full client would send this, and the message is dropped.
bool xrr_server_trusts(XrrMsgType type, pcstr name, const XrrUp& up);
bool xrr_server_is_item(pcstr section);  // something that can lie in a bag
// Client, automatic checks only: TYPE and the message's bytes in hex, to the server as they are.
void xrr_client_test_send(pcstr args);

// Squads. Without -s3_ingame everybody on the map is one party, as upstream has it.
bool xrr_squad_shares(u64 first, u64 second);  // server: may one see the other's marks, pings and target
// Whether one cannot hurt the other, wherever players may fight each other.
inline bool xrr_squad_spares(u64 first, u64 second) { return xrr_server_ingame() && xrr_squad_shares(first, second); }
bool xrr_squad_mate(u64 netid);                // client: show this player's name and position
// Squadmates on other maps hear of it from their own server.
void xrr_squad_tell_goodwill(pcstr community, s32 value, bool is_delta);
void xrr_squad_tell_info(pcstr info, bool known);

// A new world jumps to its map first, then nothing moves it to another one.
void xrr_keep_level();
// To the owner's squadmates, except one connection.
bool xrr_squad_send(XrrHost& host, u64 owner, HSteamNetConnection except, XrrMsgType type, const xr_vector<u8>& payload);
void xrr_squad_relay(XrrUp& up);
// xrr_send_any, but the host sends to the squad it works for.
bool xrr_squad_send_any(XrrMsgType type, const xr_vector<u8>& payload, HSteamNetConnection originator);

// Journals. While one is in place, the server's scripts work for that player's
// squad: its tasks, its progress, and only its members hand in items and get news.
class XrrSquadScope
{
public:
    explicit XrrSquadScope(u64 netid);
    XrrSquadScope(XrrMsgType type, const XrrUp& up);  // a request of a player
    ~XrrSquadScope();
    XrrSquadScope(const XrrSquadScope&) = delete;
    XrrSquadScope& operator=(const XrrSquadScope&) = delete;
private:
    bool m_open = false;
};
u64  xrr_squad_scope();  // 0 is the world, for everybody
bool xrr_squad_in_scope(u64 netid);
// The joiner's own journal, after the world's.
void xrr_squad_sync_join(HSteamNetConnection conn, u64 netid, lua_State* L);
// True when the key is kept by journal, and so not for everybody.
bool xrr_squad_send_mdata(XrrHost& host, const xr_string& key, const xr_vector<u8>& payload);

// Progress. Story info portions and stash marks belong to the squad that got them.
void xrr_squad_arrive(XrrHost& host, u64 netid);  // before the joiner's snapshot
bool xrr_squad_sees_info(u64 netid, pcstr info);
bool xrr_squad_has_info(u16 owner, pcstr info);   // of the known ones, does it exist in this scope
bool xrr_squad_transfer_info(const CInventoryOwner& owner, const shared_str& info, bool add);  // true when done here
bool xrr_squad_sees_spot(u64 netid, u32 id, pcstr spot);
bool xrr_squad_add_spot(u32 id, pcstr spot, bool exists);  // true when somebody has to hear of it

// Lua: XrrSquad().
void xrr_squad_script_register(lua_State* L);

// Lua: XrrTravel().
void xrr_travel_script_register(lua_State* L);
