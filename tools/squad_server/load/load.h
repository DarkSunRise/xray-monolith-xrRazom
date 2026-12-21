#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

using Bytes = std::vector<uint8_t>;

enum class XrrMsgType : uint8_t {
#define XRR_MSG(name, jf, dir, reach, scope, short_name) name,
#include "../../../src/xrGame/xrRazom/net/xrr_msg_table.h"
#undef XRR_MSG
};

struct Peer {
    int id = 0;
    uint64_t netid = 0;
    std::string nick;
    bool world = false, ready = false, failed = false;
    float x = 0, y = 0, z = 0;
    uint16_t avatar = 0xffff;
    uint64_t connected_ms = 0, ready_ms = 0;
    bool send(const Bytes& data, bool reliable = true);
    void log(const std::string& msg);

    uint32_t conn = 0;
    uint64_t dial_ms = 0;
    uint64_t rx = 0, rx_bytes = 0, tx = 0, tx_bytes = 0, send_failures = 0;
    bool connected = false, closing = false;
};
