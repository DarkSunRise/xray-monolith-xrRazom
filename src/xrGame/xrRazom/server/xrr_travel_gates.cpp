#include "stdafx.h"
#include "xrr_travel_gates.h"
#include "../core/xrr_server_mode.h"
#include "../player/xrr_peer_db.h"
#include "../player/xrr_player_manager.h"
#include "../sync/xrr_possession.h"
#include "Level.h"
#include "ai_space.h"
#include "level_graph.h"
#include "xrServer.h"
#include <cstring>
#include "../../../xrCore/platform/io.h"

XrrTravelGates& xrr_travel_gates()
{
    static XrrTravelGates gates;
    return gates;
}

bool xrr_server_can_admit_character(const XrrPeerDb& db, pcstr nickname, const XrrPlayerManager& players)
{
    const PeerPlayerData* existing = db.find(nickname);
    if (existing && existing->has_character) return true;

    // Every accepted HELLO without a character can still create one. Counting
    // the live roster releases a pending slot on disconnect, even if an empty
    // PeerDb entry remains. Saved characters already count, including offline.
    u32 claimed = db.character_count();
    for (const auto& peer : players.peers())
    {
        const PeerPlayerData* pd = db.find(peer.nickname.c_str());
        if (!pd || !pd->has_character) ++claimed;
    }
    return claimed < XrrPeerDb::profile_limit;
}

// The coordinator writes the arrival point of the exit into the record. Any other
// position belongs to another map. Then the normal entry point applies.
static bool place_at_arrival(PeerPlayerData& pd)
{
    const CLevelGraph& graph = ai().level_graph();
    if (pd.last_level != Level().name().c_str() || !_valid(pd.last_pos) || !graph.valid_vertex_position(pd.last_pos))
        return false;
    if (graph.valid_vertex_id(graph.vertex_id(pd.last_pos))) return true;
    // Exits lie at the edge of the map, so a step aside can leave the walkable area.
    const u32 nearest = graph.vertex(u32(-1), pd.last_pos);
    if (!graph.valid_vertex_id(nearest)) return false;
    const Fvector pos = graph.vertex_position(nearest);
    if (pos.distance_to(pd.last_pos) > 5.f) return false;
    pd.last_pos = pos;
    return true;
}

static bool stage_traveler(XrrPeerDb& db, pcstr nickname, u64 netid)
{
    // The local coordinator publishes by rename after the level mounted.
    // The engine VFS directory index may therefore not list the incoming file.
    string_path path;
    FS.update_path(path, "$game_saves$", "s3_incoming.xrr_peers");
#ifdef _WIN32
    HANDLE handle = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
                                FILE_ATTRIBUTE_NORMAL, nullptr);
    if (handle == INVALID_HANDLE_VALUE) return false;
    LARGE_INTEGER size{};
    xr_vector<u8> bytes;
    DWORD got = 0;
    if (GetFileSizeEx(handle, &size) && size.QuadPart >= 12 && size.QuadPart <= 16 * 1024 * 1024)
    {
        bytes.resize(size_t(size.QuadPart));
        if (!ReadFile(handle, bytes.data(), DWORD(bytes.size()), &got, nullptr)) got = 0;
    }
    CloseHandle(handle);
#else
    std::FILE* file = xr::io::open_stream(path, "rb");
    if (!file) return false;
    const auto size = std::fseek(file, 0, SEEK_END) == 0 ? std::ftell(file) : -1;
    xr_vector<u8> bytes;
    size_t got = 0;
    if (size >= 12 && size <= 16 * 1024 * 1024 && std::fseek(file, 0, SEEK_SET) == 0)
    {
        bytes.resize(size_t(size));
        got = std::fread(bytes.data(), 1, bytes.size(), file);
    }
    std::fclose(file);
#endif
    if (!got || got != bytes.size()) return false;

    IReader input(bytes.data(), int(bytes.size()));
    XrrPeerDb incoming;
    if (!incoming.load_single(input)) return false;
    PeerPlayerData* pd = incoming.find(nickname);
    if (!pd || pd->nickname != nickname || pd->netid != netid || !(pd->health >= 0.01f) ||
        pd->inventory.empty()) return false;
    for (u32 i = 0; i < pd->inventory.size(); ++i)
        if (!pd->inventory.count(0x10000u + i)) return false;

    if (!place_at_arrival(*pd))
    {
        pd->last_level.clear();
        pd->last_pos.set(0.f, 0.f, 0.f);
    }
    Msg("[s3travel] arrival at_exit=%d pos=(%.1f,%.1f,%.1f)", int(!pd->last_level.empty()), VPUSH(pd->last_pos));
    pd->last_yaw = pd->last_aim_yaw = 0.f;
    pd->relation_personal.clear(); // NPC IDs are local to the other world
    pd->palette_index = XRR_PALETTE_NONE;
    pd->last_seen = 0;
    if (!xrr_serve_peer_gear_ids(netid, *pd)) return false;
    db.adopt(std::move(*pd));
    return true;
}

bool xrr_travel_valid_name(pcstr nickname)
{
    if (!nickname || !*nickname || std::strlen(nickname) > 20) return false;
    for (pcstr p = nickname; *p; ++p)
        if (!(*p >= 'a' && *p <= 'z') && !(*p >= 'A' && *p <= 'Z') &&
            !(*p >= '0' && *p <= '9') && *p != '_') return false;
    return true;
}

bool XrrTravelGates::identity_taken(const XrrPeerDb& db, const xr_string& key, u64 netid) const
{
    for (const auto& entry : db)
        if (entry.first != key && entry.second.netid == netid) return true;
    for (const auto& entry : m_gates)
        if (entry.first != key && entry.second.netid == netid) return true;
    return false;
}

bool XrrTravelGates::waiting(pcstr nickname, u64 netid) const
{
    const auto it = m_gates.find(XrrPeerDb::to_lower(nickname));
    if (it == m_gates.end()) return false;
    const Gate& gate = it->second;
    return !gate.open && gate.wait_until && s32(gate.wait_until - GetTickCount()) > 0 &&
           gate.netid == netid && gate.nickname == nickname;
}

u32 XrrTravelGates::waiting_count() const
{
    u32 count = 0;
    for (const auto& entry : m_gates)
        count += waiting(entry.second.nickname.c_str(), entry.second.netid) ? 1u : 0u;
    return count;
}

bool XrrTravelGates::admit(const XrrPeerDb& db, pcstr nickname, u64 netid)
{
    const xr_string key = XrrPeerDb::to_lower(nickname);
    const auto gate = m_gates.find(key);
    if (!netid || gate == m_gates.end() || !gate->second.open || gate->second.nickname != nickname)
        return false;
    if (gate->second.netid && gate->second.netid != netid) return false;
    if (const auto* pd = db.find(nickname); pd && (pd->netid != netid || pd->nickname != nickname))
        return false;
    if (identity_taken(db, key, netid)) return false;
    gate->second.netid = netid; // Explicit initial seed only. LAN identity is not authentication.
    return true;
}

bool XrrTravelGates::open(XrrPeerDb& db, pcstr nickname, u64 netid)
{
    const xr_string key = XrrPeerDb::to_lower(nickname);
    if (!netid || !xrr_travel_valid_name(nickname)) return false;
    // Whoever left before choosing a character may come back with another name.
    xr_vector<xr_string> unused;
    for (const auto& entry : db)
        if (entry.second.netid == netid && !entry.second.connected && !entry.second.has_character)
            unused.push_back(entry.second.nickname);
    for (const xr_string& name : unused)
    {
        db.erase(name.c_str());
        m_gates.erase(XrrPeerDb::to_lower(name.c_str()));
    }
    const PeerPlayerData* pd = db.find(nickname);
    if ((pd && (pd->netid != netid || pd->nickname != nickname)) || identity_taken(db, key, netid)) return false;
    m_gates[key] = Gate{ nickname, netid, true };
    return true;
}

bool XrrTravelGates::command(pcstr op, pcstr nickname, u64 netid, XrrPeerDb& db,
                             const XrrPlayerManager& players, int capacity)
{
    if (!xrr_server_travel() || !g_pGameLevel || !Level().Server || !op || !xrr_travel_valid_name(nickname)) return false;
    const xr_string key = XrrPeerDb::to_lower(nickname);
    const auto gate = m_gates.find(key);
    const bool known = gate != m_gates.end();
    PeerPlayerData* pd = db.find(nickname);
    if (pd && (pd->connected || pd->nickname != nickname || (netid && pd->netid != netid))) return false;
    if (netid && identity_taken(db, key, netid)) return false;

    const auto is = [op](pcstr name) { return !std::strcmp(op, name); };
    const bool ingame = xrr_server_ingame();
    if (ingame && is("forget"))
    {
        if (pd || !netid || !known || !gate->second.wait_until || gate->second.netid != netid ||
            gate->second.nickname != nickname) return false;
        m_gates.erase(gate);
        return true;
    }

    const bool expect = ingame && is("expect"), seed = is("seed"), stage = is("stage");
    if (expect || seed || stage)
    {
        if (pd || !xrr_server_can_admit_character(db, nickname, players)) return false;
        // A character that already waits holds its own slot.
        const u32 taken = u32(players.peers().size()) + waiting_count() - (waiting(nickname, netid) ? 1u : 0u);
        if (capacity > 0 && taken >= u32(capacity)) return false;
        if (ingame && stage)
            return netid && waiting(nickname, netid) && stage_traveler(db, nickname, netid);
        if (!seed && !netid) return false;
        if (known)
        {
            // An expectation that nobody used does not block the next attempt.
            if (!expect || !gate->second.wait_until || waiting(nickname, gate->second.netid)) return false;
            m_gates.erase(gate);
        }
        if (stage && !stage_traveler(db, nickname, netid)) return false;
        m_gates.emplace(key, Gate{ nickname, netid, seed, expect ? GetTickCount() + 120000u : 0u });
        return true;
    }

    if (!pd || !pd->has_character || !pd->netid) return false;
    if (is("freeze"))
    {
        if (pd->fresh_character || !(pd->health >= 0.01f) || pd->inventory.empty()) return false;
        m_gates[key] = Gate{ nickname, pd->netid, false };
        return true;
    }
    if (!netid) return false;
    if (is("open"))
    {
        m_gates[key] = Gate{ nickname, netid, true };
        return true;
    }
    // Without a gate it is still shut since the start, and the save was older than a departure.
    if (is("drop") && (!known || (!gate->second.open && gate->second.netid == netid)))
    {
        // The disconnect path released the avatar and its lease. These marks
        // are the only IDs still allocated by this record in this generator.
        for (u16 id : pd->reserved) Level().Server->FreeID(id, 0);
        db.erase(nickname);
        if (known) m_gates.erase(gate);
        return true;
    }
    return false;
}
