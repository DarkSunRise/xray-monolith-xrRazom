#pragma once

// The Steam SDK distributed to Windows builders lacks the standalone entry
// point header. The open source GNS package provides it on other platforms.
#ifndef STEAMNETWORKINGSOCKETS_STANDALONELIB
#define STEAMNETWORKINGSOCKETS_STANDALONELIB
#endif
#include <steam/isteamnetworkingsockets.h>
#if __has_include(<steam/steamnetworkingsockets.h>)
#include <steam/steamnetworkingsockets.h>
#elif defined(_WIN32)
extern "C" {
    __declspec(dllimport) bool GameNetworkingSockets_Init(const SteamNetworkingIdentity*, SteamNetworkingErrMsg&);
    __declspec(dllimport) void GameNetworkingSockets_Kill();
}
#else
#error "Install the standalone GameNetworkingSockets development headers"
#endif
