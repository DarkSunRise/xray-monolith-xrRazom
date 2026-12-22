#include "stdafx.h"
#include "pch_script.h"
#include "xrr_squad_progress.h"
#include "../bridge/xrr_bridge_social.h"
#include "../core/xrr_buf.h"
#include "../core/xrr_lifetime.h"
#include "../core/xrr_roles.h"
#include "../net/xrr_info_filter.h"
#include "../net/xrr_net_manager.h"
#include "../net/xrr_send.h"
#include "../player/xrr_player_manager.h"
#include "../sync/xrr_pda_sync.h"
#include "../sync/xrr_peer_report.h"
#include "ai_space.h"
#include "alife_registry_container.h"
#include "alife_simulator.h"
#include "InventoryOwner.h"
#include "Level.h"
#include "map_manager.h"
#include <sstream>
#include <unordered_map>

// Story info portions and marks of stashes, by squad. The game keeps one list of
// each for its only actor. That list stays, with everything that anybody knows.
// Here is who knows it. A name without a record is the world's, for everybody.
// What a squad has done itself outweighs the world: a squad may know what others
// do not, or be done with what others still have ahead.
namespace {
struct Entry
{
    bool known = false;
    bool away = false;  // the squad did it while this player was on another map
};
struct Fact
{
    bool world = false;
    std::map<u64, Entry> players;

    bool anybody() const
    {
        if (world) return true;
        for (const auto& it : players)
            if (it.second.known) return true;
        return false;
    }
};
using Facts = std::unordered_map<std::string, Fact>;

struct Progress
{
    Facts infos;
    Facts spots;  // "id:spot"
};
XrrPerSession<Progress> s_progress;

constexpr pcstr VAR_PREFIX = "s3_progress_";
constexpr u32   VAR_COUNT = 16;

bool sees(const Fact& fact, u64 netid)
{
    bool done = false;
    for (u64 member : xrr_squad_members(netid))
    {
        const auto it = fact.players.find(member);
        if (it == fact.players.end()) continue;
        if (it->second.known) return true;
        done = true;
    }
    return !done && fact.world;
}

bool sees(const Facts& facts, const std::string& name, u64 netid)
{
    const auto it = facts.find(name);
    return it == facts.end() || sees(it->second, netid);
}

void learn(Fact& fact, u64 netid, bool known)
{
    const XrrHost* host = xrr_host();
    for (u64 member : xrr_squad_members(netid))
        fact.players[member] = Entry{ known, !host || !host->net.get_player_manager()->conn_by_netid(member) };
}

// Progress is saved as words of a text. A client can send any bytes as a name.
bool is_word(const std::string& name)
{
    return !name.empty() && std::all_of(name.begin(), name.end(), [](char c) { return u8(c) > ' '; });
}

std::string spot_name(u32 id, pcstr spot)
{
    return std::to_string(id) + ":" + spot;
}

// The game's own list.
bool listed(const shared_str& info)
{
    const KNOWN_INFO_VECTOR* list = ai().get_alife() ? ai().alife().registry().get<CInfoPortionRegistry>().object(0, true) : nullptr;
    return list && std::find(list->begin(), list->end(), info) != list->end();
}

void send_info(HSteamNetConnection conn, const std::string& name, bool add)
{
    XrrWriter writer;
    writer.w_u16(1);
    writer.w_str(name.c_str());
    xrr_send_to_conn(conn, add ? XrrMsgType::JOIN_INFO_PORTIONS : XrrMsgType::INFO_PORTION_DISABLE, writer.buf);
}

std::set<std::string> seen_by(const Facts& facts, u64 netid)
{
    std::set<std::string> result;
    for (const auto& it : facts)
        if (sees(it.second, netid)) result.insert(it.first);
    return result;
}

void write(std::ostream& out, char kind, const Facts& facts)
{
    for (const auto& it : facts)
    {
        if (!is_word(it.first)) continue;
        out << kind << ' ' << it.first << ' ' << it.second.world << ' ' << it.second.players.size();
        for (const auto& player : it.second.players)
            out << ' ' << player.first << ' ' << player.second.known << ' ' << player.second.away;
        out << '\n';
    }
}
} // namespace

bool xrr_squad_sees_info(u64 netid, pcstr info)
{
    return !xrr_server_ingame() || sees(s_progress->infos, info, netid);
}

bool xrr_squad_has_info(u16 owner, pcstr info)
{
    if (!xrr_server_ingame() || owner || !xrr_squad_scope()) return true;
    return sees(s_progress->infos, info, xrr_squad_scope());
}

bool xrr_squad_transfer_info(const CInventoryOwner& owner, const shared_str& info, bool add)
{
    if (!xrr_server_ingame() || owner.object_id() || xrr::infofilter::is_local(info.c_str())) return false;
    Facts& facts = s_progress->infos;
    const std::string name = info.c_str();
    if (!is_word(name)) return true;
    const u64 scope = xrr_squad_scope();
    const bool before = listed(info);
    auto it = facts.find(name);
    if (scope)
    {
        if ((before && sees(facts, name, scope)) == add) return true;
        if (it == facts.end())
        {
            it = facts.emplace(name, Fact()).first;
            it->second.world = before;
        }
        learn(it->second, scope, add);
    }
    else
    {
        // The world tells everybody, or ends it for everybody.
        if (add ? before && (it == facts.end() || it->second.world) : !before) return true;
        if (it != facts.end()) facts.erase(it);
        it = facts.end();
    }

    // At once, without the engine's event: it would arrive outside of this scope.
    const bool after = it == facts.end() ? add : it->second.anybody();
    if (add)
    {
        // The actor's callback only hears about what is new in the list.
        if (before) owner.CInventoryOwner::OnDisableInfo(info);
        owner.OnReceiveInfo(info);
    }
    else if (!after)
        owner.OnDisableInfo(info);
    xrr_on_info_changed(0, true, info.c_str(), add);
    return true;
}

bool xrr_squad_sees_spot(u64 netid, u32 id, pcstr spot)
{
    return !xrr_server_ingame() || sees(s_progress->spots, spot_name(id, spot), netid);
}

bool xrr_squad_add_spot(u32 id, pcstr spot, bool exists)
{
    if (!xrr_server_ingame()) return !exists;
    Facts& facts = s_progress->spots;
    const std::string name = spot_name(id, spot);
    const u64 scope = xrr_squad_scope();
    if (!exists) facts.erase(name);  // of an earlier object with this id
    const auto it = facts.find(name);
    if (exists && (it == facts.end() || (scope && sees(it->second, scope)))) return false;
    if (scope)
        learn(facts[name], scope, true);
    else
        facts.erase(name);
    return true;
}

XrrSquadSeen xrr_squad_seen(XrrHost& host)
{
    XrrSquadSeen result;
    for (const auto& peer : host.net.get_player_manager()->peers())
    {
        if (peer.departing || !peer.ready()) continue;
        result.infos[peer.netid] = seen_by(s_progress->infos, peer.netid);
        result.spots[peer.netid] = seen_by(s_progress->spots, peer.netid);
    }
    return result;
}

void xrr_squad_send_changes(XrrHost& host, const XrrSquadSeen& before)
{
    // Copies: a failed send may close its peer.
    const XrrSquadSeen after = xrr_squad_seen(host);
    const auto peers = host.net.get_player_manager()->peers();
    for (const auto& peer : peers)
    {
        const auto was = before.infos.find(peer.netid), now = after.infos.find(peer.netid);
        if (was == before.infos.end() || now == after.infos.end()) continue;
        for (const auto& name : now->second)
            if (!was->second.count(name)) send_info(peer.conn, name, true);
        for (const auto& name : was->second)
            if (!now->second.count(name)) send_info(peer.conn, name, false);

        const auto& old_spots = before.spots.at(peer.netid);
        const auto& new_spots = after.spots.at(peer.netid);
        for (const auto& name : old_spots)
        {
            if (new_spots.count(name)) continue;
            const size_t colon = name.find(':');
            XrrPdaSync::send_stash_hidden(peer.conn, std::stoul(name), name.c_str() + colon + 1);
        }
        if (!std::includes(old_spots.begin(), old_spots.end(), new_spots.begin(), new_spots.end()))
            XrrPdaSync::emit_stash_join_bulk(peer.conn, peer.netid);
    }
}

void xrr_squad_leave(XrrHost& host, u64 netid)
{
    PeerPlayerData* record = nullptr;
    for (auto& it : host.net.peer_db())
        if (it.second.netid == netid) record = &it.second;
    if (!record) return;
    std::string values[VAR_COUNT];
    u32 last = 0;
    values[0] = ".";  // also tells that there is nothing, rather than no news
    for (const auto& it : s_progress->infos)
    {
        const auto own = it.second.players.find(netid);
        if (own == it.second.players.end()) continue;
        const std::string item = (own->second.known ? " +" : " -") + it.first;
        if (values[last].size() + item.size() > XRR_PEER_VAR_VALUE_MAX && ++last == VAR_COUNT)
        {
            Msg("![s3server] progress of %llu does not fit in the record", static_cast<unsigned long long>(netid));
            break;
        }
        values[last] += item;
    }
    for (u32 i = 0; i < VAR_COUNT; ++i)
    {
        const xr_string key = (VAR_PREFIX + std::to_string(i)).c_str();
        if (values[i].empty())
            record->vars.erase(key);
        else
            record->vars[key] = values[i].c_str();
    }
}

void xrr_squad_arrive(XrrHost& host, u64 netid)
{
    if (!xrr_server_ingame()) return;
    PeerPlayerData* record = xrr_peer_data_for(host, netid);
    if (!record || !record->vars.count((VAR_PREFIX + std::string("0")).c_str())) return;

    std::map<std::string, bool> carried;
    for (u32 i = 0; i < VAR_COUNT; ++i)
    {
        const auto it = record->vars.find((VAR_PREFIX + std::to_string(i)).c_str());
        if (it == record->vars.end()) continue;
        std::istringstream in(it->second.c_str());
        std::string item;
        while (in >> item)
            if (item.size() > 1) carried[item.substr(1)] = item[0] == '+';
        record->vars.erase(it);
    }

    const XrrSquadSeen before = xrr_squad_seen(host);  // by those who are here already
    // The list replaces what this map remembers of the player, except for news from the squad.
    Facts& facts = s_progress->infos;
    for (auto& it : facts)
    {
        const auto own = it.second.players.find(netid);
        if (own != it.second.players.end() && !own->second.away) it.second.players.erase(own);
    }
    for (const auto& item : carried)
    {
        const auto found = facts.find(item.first);
        Fact& fact = found == facts.end() ? facts[item.first] : found->second;
        if (found == facts.end()) fact.world = listed(item.first.c_str());
        fact.players.emplace(netid, Entry{ item.second, false });
    }
    KNOWN_INFO_VECTOR* list = ai().alife().registry().get<CInfoPortionRegistry>().object(0, true);
    for (auto& it : facts)
    {
        const auto own = it.second.players.find(netid);
        if (own != it.second.players.end()) own->second.away = false;
        const shared_str info = it.first.c_str();
        const bool had = listed(info), has = it.second.anybody();
        if (!list || had == has) continue;
        if (has)
            list->push_back(info);
        else
            list->erase(std::find(list->begin(), list->end(), info));
    }
    xrr_squad_send_changes(host, before);
    Msg("[s3server] progress of %llu arrived: %u", static_cast<unsigned long long>(netid), u32(carried.size()));
}

std::string xrr_squad_save_progress()
{
    Facts& spots = s_progress->spots;
    for (auto it = spots.begin(); it != spots.end();)
    {
        const size_t colon = it->first.find(':');
        const bool exists = Level().MapManager().HasMapLocation(it->first.c_str() + colon + 1, u16(std::stoul(it->first)));
        it = exists ? std::next(it) : spots.erase(it);
    }
    std::ostringstream out;
    write(out, 'i', s_progress->infos);
    write(out, 's', spots);
    return out.str();
}

void xrr_squad_load_progress(pcstr text)
{
    Progress loaded;
    std::istringstream lines(text ? text : "");
    std::string line;
    while (std::getline(lines, line))
    {
        std::istringstream in(line);
        char kind;
        std::string name;
        Fact fact;
        u32 count = 0;
        in >> kind >> name >> fact.world >> count;
        while (in && count--)
        {
            u64 netid = 0;
            Entry entry;
            in >> netid >> entry.known >> entry.away;
            fact.players[netid] = entry;
        }
        if (!in)
        {
            // One lost fact is better than a map that never starts again.
            Msg("![s3server] unreadable progress skipped: %.80s", line.c_str());
            continue;
        }
        (kind == 'i' ? loaded.infos : loaded.spots)[name] = std::move(fact);
    }
    *s_progress = std::move(loaded);
}
