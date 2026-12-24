#include "stdafx.h"
#include "pch_script.h"
#include "xrr_server_hooks.h"
#include "xrr_squad_progress.h"
#include "../ai/xrr_ai_flags.h"
#include "../core/xrr_bench_phases.h"
#include "../core/xrr_engine_bridge.h"
#include "../core/xrr_id_space.h"
#include "../core/xrr_lua_call.h"
#include "../core/xrr_population_probe.h"
#include "../net/xrr_dispatch_ctx.h"
#include "../net/xrr_host_transition.h"
#include "../net/xrr_link.h"
#include "../net/xrr_net_manager.h"
#include "../net/xrr_world_entry.h"
#include "../player/xrr_peer_proxy.h"
#include "../player/xrr_player_manager.h"
#include "../sync/xrr_entity_release.h"
#include "Actor.h"
#include "Level.h"
#include "ai_space.h"
#include "script_engine.h"
#include "xrr_checkpoint.h"
#include <luabind/detail/class_rep.hpp>
#include <luabind/detail/object_rep.hpp>
#include <unordered_map>
#include <unordered_set>

bool xrr_checkpoint::selects_default(const luabind::wrap_base& self, const char* method)
{
    const auto& ref = luabind::detail::wrap_access::ref(self);
    auto* L = ref.state();
    ref.get(L);
    auto* obj = static_cast<luabind::detail::object_rep*>(lua_touserdata(L, -1));
    if (!obj) { lua_pop(L, 1); return false; }
    // luabind installs function_dispatcher for native methods. Its member
    // selection always resolves such a closure to the static implementation.
    // Lua overrides and all other C functions still use the original wrapper.
    obj->crep()->get_table(L);
    lua_getfield(L, -1, method);
    const bool native = lua_tocfunction(L, -1) == luabind::detail::class_rep::function_dispatcher;
    lua_pop(L, 3);
    return native;
}

// Network dispatch remains on the frame pump while the simulation timer is paused.
// Only Lua requests idle, after the last disconnect checkpoint is complete.
namespace {
bool server_idle = false;
u32 server_poll_at = 0;
}

// Item numbers come from the clients. A transfer can be half reported, and a client
// can name an item that is not its own. The coordinator refuses such a roster.
void xrr_server_settle_items(XrrNetManager& mgr)
{
    if (!xrr_server_travel()) return;
    const auto holds = [&mgr](const PeerPlayerData& record, u32 id)
    {
        if (!record.connected) return true;  // reserved for the character since it left
        const CSE_Abstract* entity = id < u16(-1) ? xrr_server_entity(u16(id)) : nullptr;
        const u16 avatar = mgr.dummies().avatar_id(record.netid);
        return entity && avatar != u16(-1) && entity->ID_Parent == avatar;
    };
    std::unordered_map<u32, PeerPlayerData*> owners;
    for (auto& it : mgr.peer_db())
    {
        PeerPlayerData& record = it.second;
        for (auto item = record.inventory.begin(); item != record.inventory.end();)
        {
            const u32 id = item->first;
            PeerPlayerData*& owner = owners.emplace(id, &record).first->second;
            if (owner == &record)
            {
                ++item;
                continue;
            }
            const bool take = !holds(*owner, id) && holds(record, id);
            Msg("![s3server] item %u of two characters stays with %s", id,
                (take ? record : *owner).nickname.c_str());
            if (take)
            {
                owner->inventory.erase(id);
                owner = &record;
                ++item;
            }
            else
                item = record.inventory.erase(item);
        }
    }
}

// Borrow live avatars only for the synchronous QA pass after the worker join.
u32 xrr_server_light_avatars(IRenderable** out, u32 capacity)
{
    auto* mgr = XrrNetManager::get();
    if (!mgr || !mgr->is_host() || !mgr->is_game_loaded() || !xrr_world_ready() ||
        !xrr_host_transition().settled())
        return 0;

    u32 count = 0;
    for (const auto& peer : mgr->get_player_manager()->peers())
    {
        if (count == capacity) break;
        const u16 id = mgr->dummies().avatar_id(peer.netid);
        if (id == u16(-1)) continue;
        CActor* actor = smart_cast<CActor*>(Level().Objects.net_Find(id));
        if (actor && !actor->getDestroy() && actor->g_Alive())
            out[count++] = actor;
    }
    return count;
}

// QA only. Batch per-frame intervals so the measurement itself costs one
// log write per second. Sample the live game registry independently of sockets.
void xrr_server_load_tick(u32 interval_us, u32 work_us, bool paused)
{
    static u32 last_ms = 0, count = 0;
    static u32 intervals[96], work[96];
    if (paused || !interval_us || !g_pGameLevel)
    {
        count = last_ms = 0;
        return;
    }
    const u32 now = GetTickCount();
    if (!last_ms) last_ms = now;
    intervals[count] = interval_us;
    work[count++] = work_us;
    xrr::bench::sample(now, count, work_us, now - last_ms >= 1000 || count == _countof(intervals));
    if (now - last_ms < 1000 && count < _countof(intervals)) return;
    auto* mgr = XrrNetManager::get();
    if (mgr && mgr->is_host())
    {
        auto* players = mgr->get_player_manager();
        u32 ready = 0, alive = 0;
        for (const auto& peer : players->peers())
            ready += players->is_ready(peer.netid) ? 1u : 0u;
        for (u16 id : mgr->dummies().ids())
        {
            CActor* a = smart_cast<CActor*>(Level().Objects.net_Find(id));
            if (a && a->g_Alive()) ++alive;
        }
        string4096 data;
        int pos = 0;
        for (u32 i = 0; i < count; ++i)
            pos += xr_sprintf(data + pos, sizeof(data) - pos, " %u/%u", intervals[i], work[i]);
        Msg("[s3bench] ms=%u peers=%u ready=%u alive=%u ids=%u samples%s",
            now, u32(players->peers().size()), ready, alive, xrr::idspace::host_available_ids(), data);
        xrr_population_probe(*mgr, now);
        xrLogger::FlushLog();
    }
    count = 0;
    last_ms = now;
}

void xrr_server_idle()
{
    XrrNetManager* mgr = XrrNetManager::get();
    if (!xrr_server_mode() || !mgr || !mgr->is_host() || mgr->has_active_peers() ||
        !mgr->is_game_loaded() || !xrr_host_transition().settled() || Device.Paused())
        return;
    Device.Pause(TRUE, TRUE, TRUE, "s3_idle");
    server_idle = !!Device.Paused();
    Msg("[s3server] idle paused=%d", int(server_idle));
    xrLogger::FlushLog();
}

void xrr_server_poll_idle(const XrrNetManager& mgr)
{
    xrr_checkpoint::poll();
    if (!server_idle) return;
    if (!Device.Paused() || mgr.has_active_peers())
    {
        server_idle = false;
        Msg("[s3server] leaving idle for player");
    }
    else if (s32(GetTickCount() - server_poll_at) >= 0 || !server_poll_at)
    {
        server_poll_at = GetTickCount() + 250;
        string_path path;
        xr_strcpy(path, FS.get_path("$app_data_root$")->m_Path);
        xr_strcat(path, "s3-command.txt");
#ifdef _WIN32
        WIN32_FILE_ATTRIBUTE_DATA attrs = {};
        if (GetFileAttributesExA(path, GetFileExInfoStandard, &attrs) && attrs.nFileSizeLow)
#else
        struct stat info{};
        if (::stat(xr::posix::path(path).c_str(), &info) == 0 && S_ISREG(info.st_mode) && info.st_size > 0)
#endif
        {
            server_idle = false;
            Device.Pause(FALSE, TRUE, TRUE, "s3_command");
            Msg("[s3server] leaving idle for command");
        }
    }
}

void xrr_server_on_goodbye(lua_State* L, u64 netid, HSteamNetConnection conn)
{
    // The controller can now freeze the offline profile before another HELLO.
    // A transport failure never reaches this callback.
    if (!L || !xrr_server_ingame()) return;
    if (XrrHost* host = xrr_host()) xrr_squad_leave(*host, netid);
    xrr_lua_push_u64_str(L, netid);
    xrr_lua_push_u64_str(L, conn);
    xrr_lua_call_safe(L, "OnS3TravelGoodbye", 2);
}

bool xrr_server_invites_to_talk(u16 npc, bool may_leave)
{
    if (!xrr_server_ingame()) return false;
    luabind::functor<void> invite;
    R_ASSERT(ai().script_engine().functor("s3_talk_host.invite", invite));
    invite(npc, may_leave);
    return true;
}

void xrr_server_hold_joins(xr_vector<XrrRawMessage>& deferred, xr_vector<XrrRawMessage>& msgs, u8 join_type)
{
    // A cut ran in this or the previous dedicated frame. Use the existing
    // backlog for waiting joins, after other connections' regular traffic.
    // Once a sender is held, its entire remaining FIFO follows it, including
    // any save reports and the final goodbye. No extra long-lived queue.
    std::unordered_set<HSteamNetConnection> blocked;
    xr_vector<XrrRawMessage> waiting;
    auto hold_joins = [&](xr_vector<XrrRawMessage>& queue)
    {
        for (auto& msg : queue)
        {
            if (msg.data.empty()) continue;
            if (msg.data[0] == join_type) blocked.insert(msg.sender);
            else if (blocked.find(msg.sender) == blocked.end()) continue;
            waiting.push_back(std::move(msg));
            msg.data.clear();
        }
    };
    hold_joins(deferred);
    hold_joins(msgs);
    if (!waiting.empty())
    {
        // Still owned by deferred if another handler flushes this frame.
        deferred.reserve(deferred.size() + msgs.size() + waiting.size());
        for (auto& msg : msgs)
            if (!msg.data.empty()) deferred.push_back(std::move(msg));
        msgs.clear();
        for (auto& msg : waiting) deferred.push_back(std::move(msg));
    }
}

void xrr_server_relay_pose(XrrUp& up, const XrrServerPose& sample, const xr_vector<u8>& relay)
{
    // The full sample is always applied on the server. Only throttle the
    // outgoing pose stream. Reliable gameplay events retain their own reach.
    auto& net = up.host.net;
    auto& players = *net.get_player_manager();
    auto* pose = players.peer_pose(sample.netid);
    if (!pose) return;
    const u32 now = GetTickCount();
    constexpr float near_sq = 80.f * 80.f;
    constexpr u32 stale_ms = 1000;
    // Forward all join seeds, full heartbeats, vitals, lean and movement
    // transitions. A stopped stream resumes at full scope on its next pose.
    const bool flags_changed = (sample.mask & AI_FLAGS) &&
        (pose->flags != sample.flags || pose->slot != sample.slot || pose->mstate != sample.mstate);
    const bool important = !pose->valid || now - pose->time_ms > stale_ms || flags_changed ||
        (sample.mask & (AI_WEAPON_STATE | AI_HEALTH | PLAYER_LEAN | PLAYER_RADIATION)) ||
        !(sample.mask & AI_POS);
    if (sample.mask & AI_FLAGS)
    {
        pose->flags = sample.flags;
        pose->slot = sample.slot;
        pose->mstate = sample.mstate;
    }
    if (sample.mask & AI_POS)
    {
        pose->valid = true;
        pose->pos = sample.pos;
        pose->time_ms = now;
    }
    const bool far_due = important || ++pose->since_far >= 4 || now - pose->far_ms >= 300;
    if (far_due)
    {
        pose->far_ms = now;
        pose->since_far = 0;
    }

    struct Counters { u32 at, near_sent, far_sent, omitted, failed; };
    static Counters counts{};
    const bool measure = xrr_server_benchmark();
    for (const auto& peer : players.peers())
    {
        if (peer.departing || !peer.ready() || peer.conn == up.conn) continue;
        // Unknown destinations get full rate until they provide a live pose.
        const bool distant = pose->valid && peer.pose.valid && now - peer.pose.time_ms <= stale_ms &&
            pose->pos.distance_to_sqr(peer.pose.pos) > near_sq;
        if (distant && !far_due && !xrr_server_all_poses())
        {
            if (measure) ++counts.omitted;
            continue;
        }
        const EResult res = net.link().send_raw(peer.conn, relay, false);
        if (measure)
        {
            if (res != k_EResultOK) ++counts.failed;
            else if (distant) ++counts.far_sent;
            else ++counts.near_sent;
        }
    }
    if (measure && now - counts.at >= 1000)
    {
        Msg("[s3aoi] ms=%u period=%u near=%u far=%u omitted=%u failed=%u all=%d", now, now - counts.at,
            counts.near_sent, counts.far_sent, counts.omitted, counts.failed, int(xrr_server_all_poses()));
        counts = { now };
    }
}
