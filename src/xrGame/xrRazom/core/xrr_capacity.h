#pragma once

// Separate from the server-mode switch so the engine's scheduler and the AI
// broadcaster can use exactly the same bound, including in an ordinary client.
constexpr int S3_SERVER_PEERS = 100;
static_assert(S3_SERVER_PEERS < 255, "the roster stores its length in a byte");

namespace xrr::idspace
{
    constexpr unsigned LEASE_INITIAL = 512;
    // A population of returning players still owns equipment while offline.
    // In the Cordon QA world ~36k ids remain after the world reserve. Budget
    // two 12.8k tranches (initial plus emergency refill) and leave room for
    // persistent gear. The host still checks actual availability at HELLO.
    constexpr unsigned LEASE_BUDGET = 12800;

    // Choose once per admission based on the configured cap. Fetching the
    // current population instead would strand oversized leases on early peers.
    constexpr unsigned lease_for_capacity(unsigned slots)
    {
        return slots <= 32 ? LEASE_INITIAL : (LEASE_BUDGET / slots / 16) * 16;
    }

    static_assert(lease_for_capacity(4) == 512 && lease_for_capacity(32) == 512);
    static_assert(lease_for_capacity(64) == 192 && lease_for_capacity(100) == 128);
    static_assert(lease_for_capacity(S3_SERVER_PEERS) >= 128, "recheck world-entry mint demand");
}
