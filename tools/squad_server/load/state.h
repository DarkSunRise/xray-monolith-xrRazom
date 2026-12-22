#pragma once
#include "load.h"

struct StateStats {
    uint64_t tx = 0, rx = 0;                  // PLAYER_STATE only
    uint64_t ai_frames = 0, ai_updates = 0;   // ALIFE_NPC_STATE_BULK packets and NPC entries
    uint64_t remote_players = 0;              // unique other senders so far
    uint64_t missed = 0;                      // sequence gaps, including coalescing
    uint64_t rx_latest_ms = 0, ai_latest_ms = 0;
    uint64_t live_players = 0;                // other senders active in the last 2 s
    uint64_t send_skips = 0;                  // 60 ms deadlines skipped locally
    uint64_t live_bots = 0;                   // excludes the optional full client
    uint64_t near_rx = 0, far_rx = 0, near_live = 0, far_live = 0;
    uint64_t tag_tx = 0, tag_rx = 0, remove_tx = 0, remove_rx = 0;
    uint64_t shot_tx = 0, shot_rx = 0, event_errors = 0;
    uint64_t crossed = 0;
};

void state_receive(Peer&, const uint8_t* data, size_t n, uint64_t now_ms);
void state_tick(Peer&, uint64_t now_ms);
void state_reset(const Peer&);  // before another map
StateStats state_stats(const Peer&);
