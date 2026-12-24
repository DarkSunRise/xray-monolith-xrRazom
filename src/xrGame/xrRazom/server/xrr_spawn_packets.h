#pragma once

#include "xrr_headless.h"

namespace xrr_simulation
{
inline void spawn_packets_consumed(INetQueue& queue)
{
    if (!no_device()) return;
    // The full initial object list can grow this pool to thousands of
    // packets. Keep the queue's ordinary low-water mark, without waiting
    // a minute to start reclaiming it. Only released packets are eligible.
    const u32 count = queue.DiscardUnused(32);
    if (xrr_server_has_flag("-s3_profile"))
        Msg("[s3headless] released spawn packets=%u bytes=%zu", count, sizeof(NET_Packet) * count);
}
}
