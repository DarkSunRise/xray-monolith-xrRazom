#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>
#include "../../../src/xrGame/xrRazom/core/xrr_capacity.h"

using Bytes = std::vector<uint8_t>;
inline constexpr int max_load_players = S3_SERVER_PEERS;
enum class Scenario { idle, move, spread, split, loose, patrol };

enum class XrrMsgType : uint8_t {
#define XRR_MSG(name, jf, dir, reach, scope, short_name) name,
#include "../../../src/xrGame/xrRazom/net/xrr_msg_table.h"
#undef XRR_MSG
};

// A round trip over the map, as the server of a QA world has listed its places.
struct Stop { float x, y, z, at; };  // metres from the start
struct Walk {
    std::vector<Stop> stops;         // the last one is the first one again
    float length() const { return stops.empty() ? 0 : stops.back().at; }
};

struct Peer {
    int id = 0;
    uint64_t netid = 0;
    std::string nick;
    std::string level;
    bool world = false, ready = false, failed = false;
    float x = 0, y = 0, z = 0;
    uint16_t avatar = 0xffff;
    Scenario scenario = Scenario::idle;
    uint16_t lease = 0;
    // A lasting world. The bot plays in a crowd at home, on whatever map that is.
    bool online = false;
    std::string faction = "stalker", home_level;
    float home_x = 0, home_y = 0, home_z = 0;
    const Walk* walk = nullptr;  // instead of standing there
    int port = 0, route = 0;  // of this map, and of the one it was sent to
    unsigned moves = 0;
    uint64_t refill_due_ms = 0;
    bool refill_sent = false;
    unsigned refill_responses = 0, refill_ids = 0, lease_unique = 0, lease_conflicts = 0;
    int player_count = 0;
    uint64_t first_netid = 0, hold_ms = 0, hold_end_ms = 0;
    bool tags = false, shots = false, cross = false;
    bool is_bot(uint64_t remote) const {
        return remote >= first_netid && remote < first_netid + 2ull * player_count &&
               (remote - first_netid) % 2 == 0;
    }
    uint64_t connected_ms = 0, ready_ms = 0;
    bool send(const Bytes& data, bool reliable = true);
    void log(const std::string& msg);

    uint32_t conn = 0;
    uint64_t dial_ms = 0;
    uint64_t rx = 0, rx_bytes = 0, tx = 0, tx_bytes = 0, send_failures = 0;
    bool connected = false, closing = false;
};
