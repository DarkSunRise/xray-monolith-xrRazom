#include "stdafx.h"
#include "pch_script.h"
#include "xrr_server_hooks.h"
#include "xrr_squad_journal.h"
#include "../net/xrr_dispatch_ctx.h"
#include "../net/xrr_send.h"
#include "../core/xrr_lifetime.h"
#include "../sync/xrr_join_sync.h"
#include "../sync/xrr_world_mdata.h"
#include "ai_space.h"
#include "alife_registry_wrappers.h"
#include "GameTask.h"
#include "GameTaskManager.h"
#include "Level.h"
#include "script_engine.h"

// Every squad has its own journal of tasks. s3_journal_host.script keeps the
// journals and puts one of them in place while the scripts work for its player,
// which s3_player_host.script decides.
// Here are the engine's list of tasks, which is one per journal too, and the
// requests of players, which are such work.
namespace {
struct Scope
{
    u64 netid = 0;
    u16 journal = 0;
};
XrrPerSession<Scope> s_scope;

// What a player asks for or reports in these messages concerns the squad: its
// tasks, its progress, its standing with the factions.
bool for_journal(XrrMsgType type)
{
    switch (type)
    {
    case XrrMsgType::JOIN_INFO_PORTIONS:
    case XrrMsgType::INFO_PORTION_DISABLE:
    case XrrMsgType::QUEST_LIST_REQUEST:
    case XrrMsgType::QUEST_ACCEPT:
    case XrrMsgType::QUEST_SKIP:
    case XrrMsgType::FORCED_TASK:
    case XrrMsgType::MAP_SPOT_DELTA:
    case XrrMsgType::PEER_STASH_DEPLOY:
    case XrrMsgType::PDA_STASH_REVEAL:
    case XrrMsgType::PEER_GOODWILL:
    case XrrMsgType::ACHIEVEMENT_EARNED:
    case XrrMsgType::ENCYCLOPEDIA_UNLOCKED:
    case XrrMsgType::ROUTE_OPENED:
    case XrrMsgType::INTERACT:  // a button of the story
        return true;
    default:
        return false;
    }
}
} // namespace

XrrSquadScope::XrrSquadScope(u64 netid)
{
    if (!xrr_server_ingame() || !netid) return;
    luabind::functor<void> enter;
    R_ASSERT(ai().script_engine().functor("s3_player_host.enter", enter));
    string32 player;
    xr_sprintf(player, "%llu", static_cast<unsigned long long>(netid));
    enter(static_cast<pcstr>(player));
    m_open = true;
}

XrrSquadScope::XrrSquadScope(XrrMsgType type, const XrrUp& up) : XrrSquadScope(for_journal(type) ? up.sender : 0) {}

XrrSquadScope::~XrrSquadScope()
{
    if (!m_open) return;
    luabind::functor<void> leave;
    R_ASSERT(ai().script_engine().functor("s3_player_host.leave", leave));
    leave();
}

u64 xrr_squad_scope()
{
    return s_scope->netid;
}

bool xrr_squad_in_scope(u64 netid)
{
    return xrr_squad_shares(netid, s_scope->netid);
}

void xrr_squad_set_scope(u64 netid, u16 journal)
{
    s_scope->netid = netid;
    if (s_scope->journal == journal) return;
    s_scope->journal = journal;
    Level().GameTaskManager().SelectJournal(journal);
}

void xrr_squad_move_task(const shared_str& id, u16 from, u16 to)
{
    CGameTaskWrapper tasks;
    vGameTasks& target = tasks.registry().objects(to);
    vGameTasks& source = tasks.registry().objects(from);
    for (auto it = source.begin(); it != source.end();)
    {
        if (it->task_id == id)
        {
            target.push_back(*it);
            it = source.erase(it);
        }
        else
            ++it;
    }
}

void xrr_squad_sync_join(HSteamNetConnection conn, u64 netid, lua_State* L)
{
    if (!xrr_server_ingame()) return;
    XrrSquadScope scope(netid);
    XrrJoinSync::tasks(conn, netid, L);
    xrr_world_mdata_send_join(conn, L);
}

bool xrr_squad_send_mdata(XrrHost& host, const xr_string& key, const xr_vector<u8>& payload)
{
    if (!xrr_server_ingame() || key != "multifetch_data") return false;
    // What the tasks of one journal ask for. The world's rotation has nothing to add.
    if (xrr_squad_scope())
        xrr_squad_send(host, xrr_squad_scope(), k_HSteamNetConnection_Invalid, XrrMsgType::WORLD_MDATA, payload);
    return true;
}
