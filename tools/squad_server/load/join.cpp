#include "join.h"

#include <array>
#include <cmath>
#include <cstring>
#include <fstream>
#include <map>
#include <sstream>
#include <stdexcept>

namespace {
using Msg = XrrMsgType;
constexpr uint8_t protocol = 162;
constexpr char version[] = "1.6-s3ds.3";

// Must match the message-table build used by XrrRpcDispatcher.
constexpr uint32_t fnv(const char* s, uint32_t hash) {
    while (*s) hash = (hash ^ uint8_t(*s++)) * 16777619u;
    return hash;
}
constexpr uint32_t table_id() {
    uint32_t h = 2166136261u;
#define XRR_MSG(name, jf, dir, reach, scope, short_name) \
    h = fnv((jf) ? #name "+" : #name, h); h = fnv(#dir, h); h = fnv(#reach, h); h = fnv(#scope, h);
#include "../../../src/xrGame/xrRazom/net/xrr_msg_table.h"
#undef XRR_MSG
    return h;
}
constexpr uint32_t table = table_id();

struct Profile {
    uint32_t config = 0, tasks = 0, spawn = 0;
};
Profile profile;

struct Packet {
    Bytes b;
    explicit Packet(Msg type) : b{uint8_t(type)} {}
    void u8(uint8_t v) { b.push_back(v); }
    void u16(uint16_t v) { u8(uint8_t(v)); u8(uint8_t(v >> 8)); }
    void u32(uint32_t v) { u16(uint16_t(v)); u16(uint16_t(v >> 16)); }
    void u64(uint64_t v) { u32(uint32_t(v)); u32(uint32_t(v >> 32)); }
    void f32(float v) { uint32_t n; std::memcpy(&n, &v, 4); u32(n); }
    void str(const std::string& v) {
        u16(uint16_t(v.size()));
        b.insert(b.end(), v.begin(), v.end());
    }
};

struct Read {
    const uint8_t* ptr;
    size_t left;
    const uint8_t* take(size_t n) {
        if (n > left) throw std::runtime_error("short join packet");
        const auto* start = ptr;
        left -= n;
        ptr += n;
        return start;
    }
    uint16_t u16() { const auto* p = take(2); return uint16_t(p[0] | p[1] << 8); }
    uint32_t u32() { const uint32_t lo = u16(); return lo | uint32_t(u16()) << 16; }
    float f32() { const uint32_t n = u32(); float v; std::memcpy(&v, &n, 4); return v; }
    std::string str() { const auto n = u16(); return {reinterpret_cast<const char*>(take(n)), n}; }
};

enum class Phase { Hello, Selected, Destination, Rows, Received, Build, Ready, Pre, Bulk, Live };
struct Entry {
    Phase phase = Phase::Hello;
    uint32_t lvid = 0, gvid = 0;
    uint32_t chunks = 0, bytes = 0, crc = 0xffffffffu;
    uint64_t next_ms = 0;
};
std::array<Entry, max_load_players + 1> entries;
// All GNS connections are polled on one thread. Keep every observed reservation
// until the entire run ends, including the initial IDs of the requesting peer.
// Each map of a lasting world has its own IDs.
std::map<int, std::array<uint8_t, 65536>> lease_owners;

constexpr auto make_crc_table() {
    std::array<uint32_t, 256> out{};
    for (uint32_t i = 0; i < 256; ++i) {
        uint32_t c = i;
        for (int j = 0; j < 8; ++j) c = (c >> 1) ^ ((c & 1) ? 0xedb88320u : 0u);
        out[i] = c;
    }
    return out;
}
constexpr auto crc_table = make_crc_table();

void require(bool ok, const char* text) {
    if (!ok) throw std::runtime_error(text);
}
void fail(Peer& peer, const std::string& error) {
    peer.failed = true;
    peer.log("JOIN_ERROR " + error);
}
void send(Peer& peer, const Packet& packet) {
    if (!peer.send(packet.b, true)) fail(peer, "reliable send failed");
}

void read_lease(Peer& p, Read& r, uint16_t count) {
    auto& lease_owner = lease_owners[p.port];
    for (unsigned i = 0; i < count; ++i) {
        const uint16_t id = r.u16();
        // Actor 0, the host and self wire sentinels and the invalid ID are reserved.
        require(id && id < 0xfffd, "reserved ID in grant");
        if (lease_owner[id]) {
            ++p.lease_conflicts;
            throw std::runtime_error("duplicate lease ID=" + std::to_string(id) +
                                     " prior_peer=" + std::to_string(lease_owner[id]));
        }
        lease_owner[id] = uint8_t(p.id);
        ++p.lease_unique;
    }
}

// Mirror the 29 starter items in the QA client's first inventory, before
// the persistence test grants a PM. Each item occupies its own world ID.
void select_character(Peer& p) {
    static constexpr const char* items[] = {
        "itm_backpack", "wpn_knife", "bandage", "bandage", "bandage", "batteries_dead",
        "batteries_dead", "bolt", "bolts_pack", "bolts_pack", "box_matches", "box_matches",
        "box_matches", "box_matches", "cash", "cigarettes_russian", "cigarettes_russian",
        "detector_radio", "detector_simple", "device_pda_1", "flask", "grooming",
        "itm_actor_backpack", "jgut", "picture_woman", "stalker_patch", "swiss_knife",
        "tushonka", "vodka"
    };
    Packet msg(Msg::PEER_CHARACTER_SELECT);
    msg.u64(p.netid);
    msg.str(p.faction);
    msg.u32(5000);
    msg.u16(uint16_t(sizeof(items) / sizeof(items[0])));
    for (const auto* item : items) { msg.str(item); msg.u16(1); }
    send(p, msg);
}

// Verify order and the packed CRC without inflating the game database.
void read_rows(Entry& e, Read& r) {
    switch (r.u16()) {
    case 0xffff: // BEGIN
        require(e.phase == Phase::Destination && r.left == 2, "unexpected rows header");
        e.phase = Phase::Rows;
        break;
    case 0xfffc: // CHUNK
        require(e.phase == Phase::Rows && r.u16() == e.chunks && r.left && r.left <= 65536,
                "missing or invalid rows chunk");
        ++e.chunks;
        e.bytes += uint32_t(r.left);
        for (size_t i = 0; i < r.left; ++i)
            e.crc = crc_table[(e.crc ^ r.ptr[i]) & 255] ^ (e.crc >> 8);
        break;
    case 0xfffb: // END
        require(e.phase == Phase::Rows && e.bytes && r.u16() == e.chunks &&
                r.u32() == e.bytes && r.u32() == ~e.crc && r.left == 8,
                "rows snapshot count, length or CRC mismatch");
        e.phase = Phase::Received;
        break;
    default: throw std::runtime_error("unknown rows sub-action");
    }
}
} // namespace

void join_profile(const std::string& path) {
    std::ifstream log(path);
    require(log.good(), "cannot open full QA client log");
    bool compatible = false;
    uint32_t messages = 0;
    Profile next;
    std::string line;
    while (std::getline(log, line)) {
        if (line.find(std::string("[xrRazom] mod v") + version + ", protocol " +
                      std::to_string(protocol)) != std::string::npos) compatible = true;
        auto read = [&](const char* marker, uint32_t& result) {
            const auto pos = line.find(marker);
            if (pos == std::string::npos) return;
            size_t digits = 0;
            result = uint32_t(std::stoul(line.substr(pos + std::strlen(marker), 8), &digits, 16));
            require(digits == 8, "invalid content fingerprint");
        };
        read("[xrRazom] config fingerprint: ", next.config);
        read("[xrRazom] message table fingerprint: ", messages);
        read("[xrRazom][PstorEssentials] classifier ready: task ltx loaded (sections crc ", next.tasks);
        read("[xrRazom] spawn fingerprint: ", next.spawn);
    }
    require(compatible && messages == table, "incompatible QA client protocol or message table");
    require(next.config && next.tasks && next.spawn, "missing QA content fingerprints");
    profile = next;
    lease_owners.clear();
}

void join_connect(Peer& p, uint64_t) {
    if (!profile.config || p.id < 1 || p.id > max_load_players || !p.netid) return fail(p, "invalid load profile");
    entries[p.id] = Entry{};
    p.world = p.ready = false;
    Packet msg(Msg::HELLO);
    msg.u8(protocol); msg.str(version); msg.u32(0);
    msg.u64(p.netid); msg.str(p.nick);
    msg.u32(profile.config); msg.u32(table); msg.u32(profile.tasks); msg.u32(profile.spawn);
    msg.u32(0); // No per-file diagnostics. All four compatibility checks remain active.
    if (p.online) {
        char key[65]; // Of a QA account. It only has to be the same next time.
        std::snprintf(key, sizeof(key), "%064llx", static_cast<unsigned long long>(p.netid));
        msg.str(key);
    }
    send(p, msg);
}

void join_receive(Peer& p, const uint8_t* data, size_t n, uint64_t now) {
    if (!n || p.failed) return;
    Entry& e = entries.at(p.id);
    Read r{data + 1, n - 1};
    try {
        switch (Msg(data[0])) {
        case Msg::HELLO_MODS_DIFF: throw std::runtime_error("client profile differs from server");
        case Msg::SHOW_START:
            require(e.phase == Phase::Hello, "unexpected SHOW_START");
            select_character(p);
            e.phase = Phase::Selected;
            break;
        case Msg::LOAD_LEVEL:
            require(e.phase == Phase::Selected || e.phase == Phase::Hello, "level changed during load test");
            p.level = r.str();
            require(p.online || p.level == "l01_escape" || (p.level == "l05_bar" && p.scenario == Scenario::idle),
                    "expected Cordon, or Bar in the idle scenario");
            e.lvid = r.u32(); e.gvid = r.u32();
            p.x = r.f32(); p.y = r.f32(); p.z = r.f32();
            require(r.left == 5 && std::isfinite(p.x) && std::isfinite(p.y) && std::isfinite(p.z),
                    "invalid spawn position");
            p.log("DEST level=" + p.level);
            e.phase = Phase::Destination;
            break;
        case Msg::WORLD_ROWS: read_rows(e, r); break;
        case Msg::WORLD_CREATE: {
            require(e.phase == Phase::Received, "world missing before WORLD_CREATE");
            const auto lease = r.u16();
            require(lease && lease == p.lease, "unexpected initial ID grant");
            read_lease(p, r, lease);
            r.take(12);
            require(r.str() == p.faction && r.f32() > 0.f, "unexpected faction or dead character");
            p.world = true;
            e.phase = Phase::Build;
            e.next_ms = now + 150;
            p.log("WORLD_OK bytes=" + std::to_string(e.bytes) + " chunks=" + std::to_string(e.chunks) +
                  " lease=" + std::to_string(lease));
            break;
        }
        case Msg::ID_LEASE_GRANT: {
            ++p.refill_responses;
            require(e.phase == Phase::Live && p.refill_sent && p.refill_responses == 1,
                    "unsolicited or duplicate ID_LEASE_GRANT");
            const auto count = r.u16();
            require(count == refill_wanted(p.lease) && r.left == size_t(count) * 2,
                    "short, oversized or malformed ID_LEASE_GRANT");
            read_lease(p, r, count);
            p.refill_ids = count;
            break;
        }
        case Msg::JOIN_PRE_COMPLETE:
            require(e.phase == Phase::Ready, "unexpected JOIN_PRE_COMPLETE");
            e.phase = Phase::Pre;
            break;
        case Msg::JOIN_BULK_COMPLETE:
            require(e.phase == Phase::Pre, "unexpected JOIN_BULK_COMPLETE");
            e.phase = Phase::Bulk;
            // Host spawns avatars on the next simulation frame.
            e.next_ms = now + 300;
            break;
        case Msg::SCRIPT_EVENT: {
            if (!p.online) break;
            r.take(17); // scope, target, sender
            const auto name = r.str();
            std::istringstream args(r.str());
            std::string nonce;
            // Only a trip that the server began.
            if (name == "s3_route" && args >> nonce && nonce[0] == '0') args >> p.route;
            break;
        }
        case Msg::SESSION_RESET: throw std::runtime_error("session reset");
        default: break;
        }
    } catch (const std::exception& ex) {
        fail(p, ex.what());
    }
}

void join_leave(const Peer& p) {
    for (auto& owner : lease_owners[p.port])
        if (owner == p.id) owner = 0;
}

void join_tick(Peer& p, uint64_t now) {
    if (p.failed) return;
    if (p.ready) {
        if (p.refill_due_ms && !p.refill_sent && now >= p.refill_due_ms && now < p.hold_end_ms) {
            // Deliberate capacity probe. Do not invent item spawns or consume IDs.
            Packet msg(Msg::ID_LEASE_REFILL);
            msg.u64(p.netid);
            msg.u16(refill_wanted(p.lease));
            send(p, msg);
            p.refill_sent = !p.failed;
        }
        return;
    }
    Entry& e = entries.at(p.id);
    if (now < e.next_ms) return;
    if (e.phase == Phase::Build) {
        Packet msg(Msg::CLIENT_READY);
        msg.u64(p.netid); msg.str("actors\\stalker_hero_coc\\sviter_3"); msg.str("actor_stalker");
        msg.f32(p.x); msg.f32(p.y); msg.f32(p.z); msg.u32(e.lvid); msg.u32(e.gvid);
        msg.str(""); msg.u8(0); msg.u32(0); msg.u32(0);
        send(p, msg);
        e.phase = Phase::Ready;
    } else if (e.phase == Phase::Bulk) {
        send(p, Packet(Msg::PEER_LIVE));
        if (!p.failed) {
            e.phase = Phase::Live;
            p.ready = true;
        }
    }
}
