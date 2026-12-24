#include "stdafx.h"
#include "simulation.h"
#include "../xrr_headless.h"
#include "xrEngine/x_ray.h"
#include "xrEngine/xr_ioconsole.h"
#include <csignal>
#include <cstdio>
#include <string>

extern BOOL DllMainXrPhysics(HANDLE, DWORD, LPVOID);
extern BOOL g_bIntroFinished;
extern void compute_build_id();
extern void InitSettings();
extern void InitEngine();
extern void InitInput();
extern void InitConsole();
extern void Startup();

namespace
{
volatile std::sig_atomic_t stop_signal = 0;
bool exit_requested = false;
void stop(int) { stop_signal = 1; }
}

// The console queues disconnect and quit on the game thread. No allocations,
// logging, filesystem work or Lua calls run inside a signal handler.
namespace xrr_simulation
{
void request_exit() { exit_requested = true; }
bool running()
{
    if (stop_signal && !exit_requested)
    {
        stop_signal = 0;
        Console->Execute("quit");
    }
    return !exit_requested;
}
}

void clearDiscordPresence() {}
void updateDiscordPresence() {}
LPCSTR xr_ToUTF8(LPCSTR input, int limit)
{
    if (!input || limit <= 0) return "";
    const auto len = std::strlen(input);
    thread_local std::wstring wide;
    thread_local std::string utf8;
    wide.resize(len + 1);
    utf8.resize(3 * len + 1);
    if (!MultiByteToWideChar(1251, 0, input, -1, wide.data(), int(wide.size()))) return "";
    int n = WideCharToMultiByte(CP_UTF8, 0, wide.c_str(), -1, utf8.data(), int(utf8.size()), nullptr, nullptr);
    if (!n) return "";
    size_t end = std::min(size_t(limit), size_t(n - 1));
    while (end && (static_cast<unsigned char>(utf8[end]) & 0xc0) == 0x80) --end;
    utf8.resize(end);
    return utf8.c_str();
}

int main(int argc, char** argv)
{
    const char* fs = nullptr;
    for (int i = 1; i < argc; ++i)
    {
        if (!std::strcmp(argv[i], "-fsltx"))
        {
            if (++i == argc) return 2;
            fs = argv[i];
        }
    }

    xrr_simulation::configure(GetCommandLine());
    if (!xrr_simulation::no_device())
    {
        std::fputs("Usage: s3_sim (-s3_server | -s3_headless) [-fsltx fsgame.ltx] [game options]\n"
                   "This build supports only the windowless stage 6 simulation.\n", stderr);
        return 2;
    }
    std::signal(SIGINT, stop);
    std::signal(SIGTERM, stop);
    std::signal(SIGPIPE, SIG_IGN);
    Debug._initialize(true);
    if (!DllMainXrPhysics(nullptr, DLL_PROCESS_ATTACH, nullptr)) return 1;
    g_bIntroFinished = TRUE;
    compute_build_id();
    Core._initialize("xray", nullptr, TRUE, fs);
    InitSettings();
    if (pSettings->line_exist("string_table", "no_native_input"))
    {
        xr_strcpy(Core.UserName, "Player");
        xr_strcpy(Core.CompName, "Computer");
    }

    FPU::m24r();
    InitEngine();
    InitInput();
    InitConsole();
    Engine.External.CreateRendererList();
    Engine.External.Initialize();
    Msg("[s3native] Linux x86_64 role=%s stage=6", xrr_server_mode() ? "server" : "headless");
    Startup();
    Core._destroy();
    DllMainXrPhysics(nullptr, DLL_PROCESS_DETACH, nullptr);
    return 0;
}
