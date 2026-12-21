#pragma once
#include "load.h"

// Supply the actual full QA client log for the installed build and content.
void join_profile(const std::string& path);
void join_connect(Peer&, uint64_t now_ms);
void join_receive(Peer&, const uint8_t* data, size_t n, uint64_t now_ms);
void join_tick(Peer&, uint64_t now_ms);
