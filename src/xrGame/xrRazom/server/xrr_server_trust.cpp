#include "stdafx.h"
#include "pch_script.h"
#include "xrr_server_hooks.h"
#include "../ai/xrr_ai_flags.h"
#include "../bridge/xrr_bridge_core.h"
#include "../core/xrr_hit_wire.h"
#include "../core/xrr_item_wire.h"
#include "../core/xrr_section_placement.h"
#include "../net/xrr_dispatch_ctx.h"
#include "../net/xrr_net_manager.h"
#include "../net/xrr_send.h"
#include "../sync/xrr_entity_release.h"
#include "../sync/xrr_npc_lock.h"
#include "ai_space.h"
#include "entity_alive.h"
#include "game_graph.h"
#include "level_graph.h"
#include "Level.h"
#include <cmath>

// What the server refuses to take a client's word for. A full client never sends
// any of this, so a refusal costs an honest player nothing. What an honest one
// could send on a bad connection, such as a hit from too far, does not belong here:
// see "Trust" in tools/squad_server/ARCHITECTURE.md.
namespace {
bool finite(const Fvector& v) { return std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z); }

bool finite(const Fquaternion& q)
{
    return std::isfinite(q.x) && std::isfinite(q.y) && std::isfinite(q.z) && std::isfinite(q.w);
}

xr_string text(const XrrStrView& view) { return xr_string(view.ptr, view.len); }

bool has_line(const xr_string& section, pcstr line)
{
    return !section.empty() && pSettings->section_exist(section.c_str()) &&
        pSettings->line_exist(section.c_str(), line);
}

bool is_throwable(const xr_string& section) { return has_line(section, "class") && has_line(section, "force_min"); }

// Furniture, tents and the like: what some item of the game turns into.
bool is_placeable(const xr_string& section)
{
    static const xr_set<xr_string> known = [] {
        xr_set<xr_string> result;
        for (pcstr one : { "inv_backpack", "ph_sleepbag", "ph_tent" }) result.insert(one);
        for (const CInifile::Sect& one : pSettings->sections())
            if (pSettings->line_exist(one.Name, "placeable_section"))
                result.insert(pSettings->r_string(one.Name, "placeable_section"));
        return result;
    }();
    return known.count(section) && has_line(section, "class");
}

bool is_vertex(u32 level_vertex, u16 game_vertex)
{
    // A tent pitched off the mesh has no level vertex.
    return (level_vertex == u32(-1) || ai().level_graph().valid_vertex_id(level_vertex)) &&
        ai().game_graph().valid_vertex_id(game_vertex);
}

bool is_living_player(u32 id)
{
    if (id > 0xFFFF || !xrr_is_player_dummy(u16(id))) return false;
    const CEntityAlive* player = smart_cast<CEntityAlive*>(Level().Objects.net_Find(u16(id)));
    return player && player->g_Alive();
}

pcstr judge_state(XrrReader& rd)
{
    rd.r_u64();
    rd.r_u16();
    const u16 mask = rd.r_u16();
    bool fine = true;
    const auto number = [&] { fine &= std::isfinite(rd.r_f32()); };
    if (mask & AI_POS) fine &= finite(rd.r_vec3());
    if (mask & AI_YAW) number();
    if (mask & AI_AIM) { number(); number(); }
    if (mask & AI_HEALTH) number();
    if (mask & AI_FLAGS) { rd.r_u8(); rd.r_u8(); rd.r_u32(); }
    if (mask & AI_WEAPON_STATE) { rd.r_u8(); rd.r_u8(); }
    if (mask & PLAYER_RADIATION) number();
    if (mask & PLAYER_LEAN) number();
    if (mask & PLAYER_VEL) fine &= finite(rd.r_vec3());
    if (mask & PLAYER_PHYS)
    {
        fine &= finite(rd.r_vec3());
        fine &= finite(rd.r_quat());
    }
    return fine ? nullptr : "not a number";
}

// Players hurt each other through PEER_HIT, which knows of squads and safe places.
pcstr judge_hit(XrrMsgType type, XrrReader& rd)
{
    rd.r_u64();
    const u16 target = rd.r_u16();
    const XrrHitWire hit = XrrHitWire::read(rd);
    if (!std::isfinite(hit.power) || !std::isfinite(hit.impulse) || !std::isfinite(hit.armor_piercing) ||
        !finite(hit.dir))
        return "not a number";
    if (hit.hit_type >= ALife::eHitTypeMax) return "no such kind of hit";
    if (is_living_player(target)) return "the target is a player";
    if (type == XrrMsgType::PEER_DESTROYABLE_HIT &&
        smart_cast<CEntityAlive*>(Level().Objects.net_Find(target)))
        return "the target is alive";
    return nullptr;
}

pcstr judge_item(XrrReader& rd)
{
    const u8 op = rd.r_u8();
    switch (op)
    {
    case XRR_INTENT_ADD:
        rd.r_u32();
        rd.r_u16();
        return xrr_server_is_item(text(rd.r_str()).c_str()) ? nullptr : "not an item";
    case XRR_INTENT_TAKE:
    case XRR_INTENT_PUT:
    case XRR_INTENT_DETACH_ADDON:
    case XRR_INTENT_UNLOAD:
    case XRR_INTENT_DISASSEMBLE:
    case XRR_INTENT_CONTAINER_MUTATE:
        rd.r_u8();
        return is_living_player(rd.r_u32()) ? "the bag of a player" : nullptr;
    case XRR_INTENT_BUY:
    case XRR_INTENT_SELL:
        return is_living_player(rd.r_u32()) ? "the bag of a player" : nullptr;
    default:
        return nullptr;
    }
}

pcstr judge(XrrMsgType type, const XrrUp& up, XrrReader& rd)
{
    switch (type)
    {
    case XrrMsgType::PLAYER_STATE:
        return judge_state(rd);
    case XrrMsgType::PEER_NPC_HIT:
    case XrrMsgType::PEER_DESTROYABLE_HIT:
    case XrrMsgType::PEER_HELI_HIT:
        return judge_hit(type, rd);
    case XrrMsgType::PEER_NPC_KILLED:
        rd.r_u64();
        return is_living_player(rd.r_u16()) ? "the victim is a player" : nullptr;
    case XrrMsgType::ITEM_INTENT:
        return judge_item(rd);
    case XrrMsgType::DESPAWN_REQUEST:
    {
        const CSE_Abstract* item = xrr_server_entity(rd.r_u16());
        return item && is_living_player(item->ID_Parent) &&
            item->ID_Parent != up.host.net.dummies().avatar_id(up.sender) ? "the item of a player" : nullptr;
    }
    case XrrMsgType::NPC_UNLOCK:
    {
        const u32 npc = rd.r_u32();
        return xrr_npc_lock_is_held(npc) && !xrr_npc_lock_is_held_by(npc, up.conn) ? "busy with another player" : nullptr;
    }
    case XrrMsgType::PLAYER_GRENADE_THROW:
    {
        rd.r_u64();
        rd.r_u32();
        const xr_string section = text(rd.r_str());
        const Fvector from = rd.r_vec3(), speed = rd.r_vec3();
        if (!finite(from) || !finite(speed)) return "not a number";
        return is_throwable(section) ? nullptr : "nothing to throw";
    }
    case XrrMsgType::PEER_MINE_PLANT:
    {
        const xr_string section = text(rd.r_str());
        rd.r_u8();
        rd.r_u8();
        const Fvector pos = rd.r_vec3();
        const u32 level_vertex = rd.r_u32();
        if (!finite(pos) || !is_vertex(level_vertex, rd.r_u16())) return "no such place";
        return xrr_server_is_item(section.c_str()) ? nullptr : "not an item";
    }
    case XrrMsgType::PEER_STASH_DEPLOY:
    {
        XrrSectionPlacement place;
        if (!place.read(rd)) return nullptr;
        if (!finite(place.pos) || !is_vertex(place.lvid, place.gvid)) return "no such place";
        rd.r_str();
        const xr_string section = text(place.section);
        const bool lies_there = text(rd.r_str()) == "__no_spot";  // "Place" in the bag, of any item
        return is_placeable(section) || lies_there && xrr_server_is_item(section.c_str()) ? nullptr : "not to be placed";
    }
    case XrrMsgType::WORLD_USE_INTENT:
    {
        if (text(rd.r_str()) != "hf:place") return nullptr;
        rd.r_u32();
        rd.r_u8();
        const xr_string args = text(rd.r_str());
        return is_placeable(args.substr(0, args.find('|'))) ? nullptr : "not to be placed";
    }
    default:
        return nullptr;
    }
}
} // namespace

bool xrr_server_is_item(pcstr section)
{
    return section && has_line(section, "class") && has_line(section, "inv_weight");
}

bool xrr_server_trusts(XrrMsgType type, pcstr name, const XrrUp& up)
{
    if (!xrr_server_mode() || !g_pGameLevel) return true;
    XrrReader rd = up.rd;  // the handler reads it all again
    const pcstr why = judge(type, up, rd);
    // A message cut short is the handler's to refuse.
    if (!why || !rd.good()) return true;

    static xr_map<std::pair<u64, u8>, u32> s_refused;
    const u32 count = ++s_refused[{ up.sender, static_cast<u8>(type) }];
    if (count <= 16 || !(count & (count - 1)))  // then 32, 64…: a flood stays readable
        Msg("![s3server] refused %s of player %llu: %s (%u so far)",
            name, up.sender, why, count);
    return false;
}

void xrr_client_test_send(pcstr args)
{
    string64 name;
    int read = 0;
    XrrPeer* peer = xrr_peer();
    if (!peer || sscanf(args, "%63s %n", name, &read) < 1) return;
#define XRR_MSG(type, jf, dir, reach, scope, short_name) if (!_stricmp(name, #type)) message = int(XrrMsgType::type);
    int message = -1;
#include "../net/xrr_msg_table.h"
#undef XRR_MSG
    XrrWriter writer;
    u32 byte;
    for (pcstr hex = args + read; sscanf(hex, "%2x", &byte) == 1 && hex[1]; hex += 2) writer.w_u8(u8(byte));
    const bool sent = message >= 0 && xrr_send(*peer, static_cast<XrrMsgType>(message), writer.buf);
    Msg("[s3client] test %s, %u bytes: %s", name, u32(writer.buf.size()), sent ? "sent" : "NOT SENT");
}
