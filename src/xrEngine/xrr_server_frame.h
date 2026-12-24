#pragma once
#include <chrono>

// Frame loop of the dedicated server, which simulates without rendering.
void xrr_server_frame_submitted();
u32  xrr_server_submissions();
// Counters, then the wait for the next tick.
void xrr_server_frame_end(std::chrono::steady_clock::time_point tick_start, u32 submitted_before);
void xrr_server_idle_frame(std::chrono::steady_clock::time_point tick_start);
