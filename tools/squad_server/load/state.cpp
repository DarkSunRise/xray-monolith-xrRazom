#include "state.h"

#include <cmath>
#include <cstring>
#include <unordered_map>

namespace {
// Match xrr_player_sync.cpp and xrr_ai_flags.h. No input prediction,
// inventory simulation, firing or pathfinding runs in a load client.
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
};

struct Session {
    StateStats stats;
    uint64_t clock_ms = 0, next_ms = 0, ticks = 0;
    uint16_t seq = 0;
    std::unordered_map<uint64_t, Remote> remotes;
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

void send_pose(Peer& peer, Session& s, uint16_t mask, bool reliable) {
    // Keep feet stationary in a compact group around the spawn. Different
    // headings exercise the host's per-viewer NPC relevance calculations.
    const float phase = float(peer.id) * 2.39996323f;
    const float radius = 0.41f * std::sqrt(float(peer.id - 1));
    const float look = 1.8f * std::sin(phase + float(s.ticks % 600) * 0.0104719755f);
    Bytes packet;
    packet.reserve(97);                 // full pose, including the message type
    put(packet, XrrMsgType::PLAYER_STATE);
    put(packet, peer.netid);
    put(packet, ++s.seq);
    put(packet, mask);
    put(packet, peer.x + radius * std::cos(phase));
    put(packet, peer.y);
    put(packet, peer.z + radius * std::sin(phase));
    put(packet, look);                 // body yaw
    put(packet, look);                 // torso yaw
    put(packet, 0.f);                  // torso pitch
    if (mask & health) put(packet, 1.f);
    put(packet, uint8_t(0));           // flags
    put(packet, uint8_t(0));           // no active slot
    put(packet, uint32_t(0));          // movement state
    if (mask & weapon) put(packet, uint16_t(0)); // state and substate
    if (mask & radiation) put(packet, 0.f);
    if (mask & lean) put(packet, 0.f);
    if (mask & velocity)
        for (int i = 0; i < 3; ++i) put(packet, 0.f);
    if (mask & physics) {
        // Zero linear velocity and identity quaternion (x,y,z,w).
        for (int i = 0; i < 6; ++i) put(packet, 0.f);
        put(packet, 1.f);
    }
    put(packet, uint16_t(0));          // server fills in the upstream lag on relay
    if (peer.send(packet, reliable)) ++s.stats.tx;
}
} // namespace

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
    } else if (type == XrrMsgType::PLAYER_STATE && n >= 15) {
        const auto sender = get<uint64_t>(data + 1);
        if (!sender || sender == peer.netid) return;
        const auto seq = get<uint16_t>(data + 9);
        auto& s = sessions[peer.id];
        ++s.stats.rx;
        auto pair = s.remotes.try_emplace(sender);
        auto& remote = pair.first->second;
        if (!pair.second) {
            const uint16_t delta = uint16_t(seq - remote.seq);
            if (!delta || delta >= 0x8000) return; // duplicate or reordered
            s.stats.missed += delta - 1;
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
    for (const auto& entry : s.remotes)
        if (entry.second.seen_ms + 2000 >= s.clock_ms)
            ++result.live_players;
    return result;
}
