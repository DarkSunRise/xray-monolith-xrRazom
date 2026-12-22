#pragma once
#include "load.h"

// xrr_lease_draw first asks when less than half the batch remains.
constexpr uint16_t refill_wanted(unsigned lease) {
    return uint16_t(lease - lease / 2 + 1);
}

// Supply the actual full QA client log for the installed build and content.
void join_profile(const std::string& path);
void join_connect(Peer&, uint64_t now_ms);
void join_receive(Peer&, const uint8_t* data, size_t n, uint64_t now_ms);
void join_tick(Peer&, uint64_t now_ms);
void join_leave(const Peer&);  // for another map, its IDs are free again
