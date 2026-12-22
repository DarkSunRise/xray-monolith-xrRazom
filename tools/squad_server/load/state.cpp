#include "state.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <unordered_map>

namespace {
// Match xrr_player_sync.cpp and xrr_ai_flags.h. Poses are synthetic.
// No client collision, inventory, ballistics or pathfinding runs here.
constexpr uint64_t period_ms = 60;
constexpr uint16_t pos = 0x0001, yaw = 0x0002, aim = 0x0004, health = 0x0008;
constexpr uint16_t flags = 0x0010, weapon = 0x0100, radiation = 0x0200;
constexpr uint16_t lean = 0x0400, velocity = 0x2000, physics = 0x4000;
constexpr uint16_t idle_mask = pos | yaw | aim | flags | physics;
constexpr uint16_t full_mask = idle_mask | health | radiation | lean | velocity;
constexpr uint16_t join_mask = (full_mask & ~physics) | weapon;

struct Remote {
    uint16_t seq = 0;
    uint64_t seen_ms = 0;
    bool nearby = false;
};

struct Pose {
    float x, y, z, yaw, vx = 0, vy = 0, vz = 0;
    bool moving = false;
};

struct Session {
    StateStats stats;
    uint64_t clock_ms = 0, next_ms = 0, ticks = 0;
    uint16_t seq = 0;
    std::unordered_map<uint64_t, Remote> remotes;
    Pose pose{};
    uint64_t tag_at = 0, remove_at = 0, shot_at = 0;
    std::unordered_map<uint64_t, bool> placed;
};

// Each run has one session per QA identity, owned by the single GNS poll loop.
std::unordered_map<int, Session> sessions;

// Same little-endian wire format as XrrWriter. The test binary runs on x64.
template <typename T> void put(Bytes& packet, T value) {
    const auto* p = reinterpret_cast<const uint8_t*>(&value);
    packet.insert(packet.end(), p, p + sizeof(value));
}

template <typename T> T get(const uint8_t* src) {
    T value;
    std::memcpy(&value, src, sizeof(value));
    return value;
}

// Squads of three, evenly spread over the round. Straight from place to place:
// only what the server wakes up and simulates around them is real.
Pose walk_at(const Peer& peer, const Session& s) {
    constexpr float speed = 3.5f, gap = 2.f;
    const auto& stops = peer.walk->stops;
    const int squad = (peer.id - 1) / 3, squads = (peer.player_count + 2) / 3, member = (peer.id - 1) % 3;
    const float start = peer.walk->length() * float(squad) / float(squads) + gap * float(3 - member);
    const float at = std::fmod(start + speed * float(s.clock_ms - peer.hold_ms) * .001f, peer.walk->length());
    const auto next = std::upper_bound(stops.begin() + 1, stops.end() - 1, at,
                                       [](float value, const Stop& stop) { return value < stop.at; });
    const Stop &a = *(next - 1), &b = *next;
    const float leg = b.at - a.at, part = (at - a.at) / leg, v = speed / leg;
    const float dx = b.x - a.x, dy = b.y - a.y, dz = b.z - a.z;
    return {a.x + part * dx, a.y + part * dy, a.z + part * dz, std::atan2(dx, dz), v * dx, v * dy, v * dz, true};
}

Pose pose_at(const Peer& peer, Session& s) {
    // Fixed centre from the Cordon QA spawn. Do not accumulate offsets
    // when the server restores a returning character's saved position.
    constexpr float base_x = -221.08f, base_y = -19.94f, base_z = -168.18f;
    const float phase = float(peer.id) * 2.39996323f;
    const float look = 1.8f * std::sin(phase + float(s.ticks % 600) * 0.0104719755f);
    if (peer.online) {
        if (peer.walk && peer.hold_ms && s.clock_ms >= peer.hold_ms) return walk_at(peer, s);
        const float radius = 0.41f * std::sqrt(float(peer.id - 1));
        return {peer.home_x + radius * std::cos(phase), peer.home_y, peer.home_z + radius * std::sin(phase), look};
    }
    if (peer.level == "l05_bar") {
        // Idle only. A fixed centre keeps repeated visits from accumulating
        // offsets relative to the position saved on the previous disconnect.
        const float radius = 0.41f * std::sqrt(float(peer.id - 1));
        return {115.59f + radius * std::cos(phase), 1.0f, 65.61f + radius * std::sin(phase), look};
    }
    if (peer.scenario == Scenario::move) {
        // Concentric rings use one shared clock, preserving spacing as
        // additional players enter the world at different times.
        int slot = peer.id - 1, ring = 1;
        while (slot >= ring * 8) { slot -= ring * 8; ++ring; }
        const float radius = 1.5f + 1.7f * float(ring - 1);
        const float speed = ring % 2 ? 1.5f : -1.5f;
        const float t = float(s.clock_ms) * .001f;
        const float a = float(slot) * 6.28318531f / float(ring * 8) + speed / radius * t;
        const float vx = -speed * std::sin(a), vz = speed * std::cos(a);
        return {base_x + radius * std::cos(a), base_y, base_z + radius * std::sin(a),
                std::atan2(vx, vz), vx, 0.f, vz, true};
    }

    if (peer.scenario == Scenario::loose) {
        // Same centre and fan-out as idle, but avoid the overlapping bodies
        // on the tight spawn spiral. All players stay inside the 80 m link.
        const int slot = peer.id - 1;
        const int width = int(std::ceil(std::sqrt(float(peer.player_count))));
        const float half = float(width - 1) * .5f;
        return {base_x + float(slot % width) - half, base_y,
                base_z + float(slot / width) - half, look};
    }

    if (peer.scenario == Scenario::split || peer.scenario == Scenario::patrol) {
        // Two 5 x 10 pads on Cordon, 1067 m apart. All 100 slots sampled on
        // level.cform and checked against level.ai. The northern road slopes.
        static_assert(max_load_players <= 100, "resample both pads before adding rows");
        const int slot = (peer.id - 1) / 2;
        const float dx = float(slot % 5) - 2.f;
        float dz = float(slot / 5) - 4.5f;
        float vz = 0.f;
        const bool moving = peer.scenario == Scenario::patrol;
        if (moving) {
            // Opposite excursions within the original +/-4.5 m pads. The
            // diameter must visibly change in the server's own actor samples.
            const float t = float(s.clock_ms) * .00072f;
            const float sign = peer.id % 2 ? -1.f : 1.f;
            dz = .75f * dz + sign * std::sin(t);
            vz = sign * .72f * std::cos(t);
        }
        const float heading = moving ? (vz < 0.f ? 3.14159265f : 0.f) : look;
        if (peer.id % 2) // Military checkpoint, centre level vertex 121291.
            return {-133.7f + dx, -30.138f, -375.9f + dz, heading, 0.f, 0.f, vz, moving};
        // Road to Garbage, centre level vertex 320092.
        return {13.3f + dx, 16.355f + .0209f * dz, 680.4f + dz, heading, 0.f, .0209f * vz, vz, moving};
    }

    const bool grid = peer.scenario == Scenario::spread;
    const int group = grid ? (peer.id - 1) % 4 : 0;
    const int local = grid ? (peer.id - 1) / 4 : peer.id - 1;
    // Heights sampled at each centre in l01_escape/level.cform. These are
    // synthetic visibility groups, not claims of a navigable route.
    constexpr float heights[] = {base_y, -10.13f, -9.60f, -6.07f};
    const float radius = 0.41f * std::sqrt(float(local));
    Pose p{base_x + 140.f * float(group & 1) + radius * std::cos(phase),
           heights[group], base_z + 140.f * float(group >> 1) + radius * std::sin(phase), look};
    if (peer.cross && peer.hold_ms && local % 8 == 0 && s.clock_ms >= peer.hold_ms + 5000) {
        const float fraction = std::min(1.f, float(s.clock_ms - peer.hold_ms - 5000) / 30000.f);
        const float dx = (group & 1) ? -140.f : 140.f;
        const float dy = heights[group ^ 1] - heights[group];
        p.x += fraction * dx;
        p.y += fraction * dy;
        if (fraction < 1.f) {
            p.moving = true;
            p.vx = dx / 30.f;
            p.vy = dy / 30.f;
            p.yaw = std::atan2(p.vx, 0.f);
        } else s.stats.crossed = 1;
    }
    return p;
}

void send_pose(Peer& peer, Session& s, uint16_t mask, bool reliable) {
    const bool was_moving = s.pose.moving;
    const Pose p = s.pose = pose_at(peer, s);
    if (p.moving || was_moving) mask |= velocity;
    Bytes packet;
    packet.reserve(97);                 // full pose, including the message type
    put(packet, XrrMsgType::PLAYER_STATE);
    put(packet, peer.netid);
    put(packet, ++s.seq);
    put(packet, mask);
    put(packet, p.x);
    put(packet, p.y);
    put(packet, p.z);
    put(packet, p.yaw);                // body yaw
    put(packet, p.yaw);                // torso yaw
    put(packet, 0.f);                  // torso pitch
    if (mask & health) put(packet, 1.f);
    put(packet, uint8_t(0));           // flags
    put(packet, uint8_t(0));           // no active slot
    put(packet, uint32_t(p.moving));   // mcFwd
    if (mask & weapon) put(packet, uint16_t(0)); // state and substate
    if (mask & radiation) put(packet, 0.f);
    if (mask & lean) put(packet, 0.f);
    if (mask & velocity) {
        put(packet, p.vx); put(packet, p.vy); put(packet, p.vz);
    }
    if (mask & physics) {
        // Linear velocity and identity quaternion (x,y,z,w).
        put(packet, p.vx); put(packet, p.vy); put(packet, p.vz);
        for (int i = 0; i < 3; ++i) put(packet, 0.f);
        put(packet, 1.f);
    }
    put(packet, uint16_t(0));          // server fills in the upstream lag on relay
    if (peer.send(packet, reliable)) ++s.stats.tx;
}

void put_string(Bytes& out, const std::string& value) {
    put(out, uint16_t(value.size()));
    out.insert(out.end(), value.begin(), value.end());
}

void events(Peer& p, Session& s, uint64_t now) {
    if (!p.hold_ms) return;
    const float phase = float(p.id - 1) / float(p.player_count);
    if (p.tags) {
        if (!s.tag_at)
            s.tag_at = p.hold_ms + 250 + uint64_t(phase * std::min(14000.f, float(p.hold_end_ms - p.hold_ms - 4000)));
        if (s.remove_at && now >= s.remove_at) {
            Bytes data{uint8_t(XrrMsgType::PLAYER_TAG), 1};
            put(data, p.netid);
            if (p.send(data)) ++s.stats.remove_tx;
            s.remove_at = 0;
        }
        if (now >= s.tag_at && now + 3000 < p.hold_end_ms) {
            Bytes data{uint8_t(XrrMsgType::PLAYER_TAG), 0};
            put(data, p.netid);
            put_string(data, p.nick);
            put(data, uint8_t(0)); // point tag
            put(data, uint8_t(0)); // non-hostile
            put(data, uint16_t(5)); // expiry if disconnected before REMOVE
            put_string(data, p.level);
            put(data, s.pose.x); put(data, s.pose.y); put(data, s.pose.z);
            if (p.send(data)) ++s.stats.tag_tx;
            s.remove_at = now + 1000;
            s.tag_at = now + 15000;
        }
    }
    if (p.shots) {
        if (!s.shot_at) s.shot_at = p.hold_ms + 250 + uint64_t(phase * 2500);
        if (now >= s.shot_at && now + 2000 < p.hold_end_ms) {
            // Exercise the real relay path only. No equipped weapon, ammo
            // consumption, hit request or claim that a combatant was hit.
            Bytes data{uint8_t(XrrMsgType::ACTOR_SHOTS)};
            put(data, p.netid); put(data, uint8_t(1));
            put(data, s.pose.x); put(data, s.pose.y + 1.5f); put(data, s.pose.z);
            put(data, 0.f); put(data, 1.f); put(data, 0.f);
            if (p.send(data)) ++s.stats.shot_tx;
            s.shot_at = now + 3000;
        }
    }
}
} // namespace

void state_reset(const Peer& peer) {
    sessions[peer.id] = Session{};
}

void state_tick(Peer& peer, uint64_t now_ms) {
    if (!peer.ready || peer.failed) return;
    auto& s = sessions[peer.id];
    s.clock_ms = now_ms;
    if (!s.ticks) {
        if (!peer.netid || !std::isfinite(peer.x) || !std::isfinite(peer.y) || !std::isfinite(peer.z)) {
            peer.log("No valid spawn for player simulation");
            peer.failed = true;
            return;
        }
        send_pose(peer, s, join_mask, true);
        s.next_ms = now_ms;
    }
    if (peer.tags || peer.shots) events(peer, s, now_ms);
    if (now_ms < s.next_ms) return;
    // Advance on a fixed clock, never replay a burst after a client stall.
    const uint64_t skipped = (now_ms - s.next_ms) / period_ms;
    s.stats.send_skips += skipped;
    s.next_ms += period_ms * (1 + skipped);
    ++s.ticks;
    const bool full = s.ticks == 1 || s.ticks % 8 == 0;
    send_pose(peer, s, full ? full_mask : idle_mask, false);
}

void state_receive(Peer& peer, const uint8_t* data, size_t n, uint64_t now_ms) {
    if (!n) return;
    const auto type = static_cast<XrrMsgType>(data[0]);
    if (type == XrrMsgType::ALIFE_NPC_STATE_BULK && n >= 11) {
        // Header = type, tick (u32), host time (u32), entry count (u16).
        auto& stats = sessions[peer.id].stats;
        ++stats.ai_frames;
        stats.ai_updates += get<uint16_t>(data + 9);
        stats.ai_latest_ms = now_ms;
    } else if (type == XrrMsgType::PLAYER_TAG && n >= 10) {
        const uint64_t sender = get<uint64_t>(data + 2);
        if (!peer.is_bot(sender) || sender == peer.netid) return;
        auto& s = sessions[peer.id];
        bool& active = s.placed[sender];
        if (data[1] == 0 && !active) { active = true; ++s.stats.tag_rx; }
        else if (data[1] == 1 && active) { active = false; ++s.stats.remove_rx; }
        else ++s.stats.event_errors;
    } else if (type == XrrMsgType::ACTOR_SHOTS && n == 34) {
        const uint64_t sender = get<uint64_t>(data + 1);
        if (peer.is_bot(sender) && sender != peer.netid) ++sessions[peer.id].stats.shot_rx;
    } else if (type == XrrMsgType::PLAYER_STATE && n >= 15) {
        const auto sender = get<uint64_t>(data + 1);
        if (!sender || sender == peer.netid) return;
        const auto seq = get<uint16_t>(data + 9);
        auto& s = sessions[peer.id];
        auto pair = s.remotes.try_emplace(sender);
        auto& remote = pair.first->second;
        if (!pair.second) {
            const uint16_t delta = uint16_t(seq - remote.seq);
            if (!delta || delta >= 0x8000) return; // duplicate or reordered
            s.stats.missed += delta - 1;
        }
        ++s.stats.rx;
        if (peer.is_bot(sender) && peer.ready && n >= 25 && (get<uint16_t>(data + 11) & pos)) {
            const float dx = get<float>(data + 13) - s.pose.x;
            const float dy = get<float>(data + 17) - s.pose.y;
            const float dz = get<float>(data + 21) - s.pose.z;
            remote.nearby = dx * dx + dy * dy + dz * dz <= 80.f * 80.f;
            if (remote.nearby) ++s.stats.near_rx;
            else ++s.stats.far_rx;
        }
        remote.seq = seq;
        remote.seen_ms = now_ms;
        s.stats.rx_latest_ms = now_ms;
    }
}

StateStats state_stats(const Peer& peer) {
    const auto& s = sessions[peer.id];
    StateStats result = s.stats;
    result.remote_players = s.remotes.size();
    for (const auto& entry : s.remotes) {
        if (entry.second.seen_ms + 2000 >= s.clock_ms) {
            ++result.live_players;
            if (peer.is_bot(entry.first)) {
                ++result.live_bots;
                if (entry.second.nearby) ++result.near_live;
                else ++result.far_live;
            }
        }
    }
    return result;
}
