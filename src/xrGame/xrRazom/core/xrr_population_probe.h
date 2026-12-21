#pragma once

#include "xrr_server_mode.h"
#include "../net/xrr_net_manager.h"
#include "Actor.h"
#include "CustomMonster.h"
#include "Level.h"
#include "ai_space.h"
#include "alife_simulator.h"
#include "alife_object_registry.h"

// Called only by the benchmark sampler on the game thread. Read the actual
// level objects, independently of client reports and the scheduler view cache.
static void xrr_population_probe(XrrNetManager& mgr, u32 now)
{
    static u32 last_ms = 0;
    if (!xrr_server_benchmark() || (last_ms && now - last_ms < 3000) ||
        !g_pGameLevel || !mgr.is_game_loaded() || !ai().get_alife())
        return;
    last_ms = now;
    CTimerBase timer;
    timer.Start();

    auto& objects = Level().Objects;
    Fvector pos[S3_SERVER_PEERS];
    u32 count = 0;
    for (const auto& peer : mgr.get_player_manager()->peers())
    {
        const u16 id = mgr.dummies().avatar_id(peer.netid);
        if (id == u16(-1)) continue;
        CActor* actor = smart_cast<CActor*>(objects.net_Find(id));
        if (!actor || actor->getDestroy() || !actor->g_Alive()) continue;
        if (count == S3_SERVER_PEERS) break;
        pos[count++] = actor->Position();
    }

    // Components join transitively. A line of players can span much further
    // than 80 m while remaining a single group, hence the separate diameter.
    constexpr float link = 80.f;
    u32 component[S3_SERVER_PEERS];
    float diameter_sq = 0.f;
    for (u32 i = 0; i < count; ++i)
    {
        component[i] = i;
        for (u32 j = 0; j < i; ++j)
        {
            const float d2 = pos[i].distance_to_sqr(pos[j]);
            if (d2 > diameter_sq) diameter_sq = d2;
            if (d2 > link * link || component[i] == component[j]) continue;
            const u32 old = component[i];
            for (u32 k = 0; k <= i; ++k)
                if (component[k] == old) component[k] = component[j];
        }
    }

    struct Group { u32 size, npc, online, exclusive, stamp; };
    Group groups[S3_SERVER_PEERS] = {};
    for (u32 i = 0; i < count; ++i)
        ++groups[component[i]].size;

    // Count each live NPC and online spatial A-Life object once per group in
    // range of ANY member. Groups can overlap. Exclusive NPCs are in range of
    // one group only. Totals include objects outside all current radii.
    auto& alife = ai().alife();
    const float radius = alife.online_distance();
    u32 npc = 0, online = 0;
    const u32 object_count = objects.o_count();
    for (u32 oi = 0; oi < object_count; ++oi)
    {
        CObject* obj = objects.o_get_by_iterator(oi);
        if (!obj || obj->getDestroy() || obj->H_Parent() || smart_cast<CActor*>(obj)) continue;
        CCustomMonster* monster = smart_cast<CCustomMonster*>(obj);
        const bool live = monster && monster->g_Alive();
        const auto* se = alife.objects().object(obj->ID(), true);
        const bool active = se && se->m_bOnline && se->ID_Parent == u16(-1);
        if (!live && !active) continue;
        npc += live;
        online += active;
        Group* first = nullptr;
        bool overlap = false;
        for (u32 i = 0; i < count; ++i)
        {
            Group& g = groups[component[i]];
            if (g.stamp == oi + 1 || obj->Position().distance_to_sqr(pos[i]) > radius * radius)
                continue;
            g.stamp = oi + 1;
            g.npc += live;
            g.online += active;
            if (first) overlap = true;
            else first = &g;
        }
        if (live && first && !overlap) ++first->exclusive;
    }

    // Max tuple length is 37 (space + 3 digits + 3 slash/u32 pairs).
    // Keep the entire sample within xrLogger's 4096-byte line buffer.
    char rows[S3_SERVER_PEERS * 37 + 1] = {};
    static_assert(sizeof(rows) + 320 <= 4096);
    u32 n = 0, populated = 0, distinct = 0;
    int used = 0;
    for (const Group& g : groups)
    {
        if (!g.size) continue;
        ++n;
        populated += g.npc != 0;
        distinct += g.exclusive != 0;
        used += xr_sprintf(rows + used, sizeof(rows) - used, " %u/%u/%u/%u",
            g.size, g.npc, g.online, g.exclusive);
    }
    const u32 us = u32(timer.GetElapsed_sec() * 1000000.f);
    Msg("[s3pop] ms=%u alive=%u groups=%u diameter=%.1f link=%.1f radius=%.1f offline=%.1f "
        "npc=%u alife=%u populated=%u distinct=%u probe_us=%u clusters%s",
        now, count, n, _sqrt(diameter_sq), link, radius, alife.offline_distance(),
        npc, online, populated, distinct, us, rows);
}
