#pragma once

// Widths used by engine data structures on x86-64. File and network formats
// must keep their original 32-bit fields on LP64 hosts.
#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <cassert>
#include <cfloat>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <ctime>
#include <functional>
#include <limits>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <utility>
#include <vector>
#include <immintrin.h>
#include <strings.h>
#include <unistd.h>
#include <sys/types.h>
#include <shared_mutex>
#include "crt.h"
#include "fpclass.h"

using BYTE = unsigned char;
using WORD = std::uint16_t;
using DWORD = std::uint32_t;
using LONG = std::int32_t;
using ULONG = std::uint32_t;
using UINT = unsigned int;
using INT = int;
using FLOAT = float;
using CHAR = char;
using LPCSTR = const char*;
using LPSTR = char*;
using LPVOID = void*;
using LPCVOID = const void*;
using LPBYTE = BYTE*;
using HANDLE = void*;
using HFONT = void*;
using boolean = unsigned char;
constexpr unsigned WM_USER = 0x0400;
using HWND = void*;
using HMODULE = void*;
using HINSTANCE = void*;
using HRESULT = std::int32_t;
using LONGLONG = std::int64_t;
using DWORD_PTR = std::uintptr_t;
using ULONG_PTR = std::uintptr_t;
union LARGE_INTEGER
{
    struct { DWORD LowPart; LONG HighPart; };
    int64_t QuadPart;
};
using PLARGE_INTEGER = LARGE_INTEGER*;
inline bool QueryPerformanceCounter(PLARGE_INTEGER value)
{
    using namespace std::chrono;
    value->QuadPart = duration_cast<nanoseconds>(steady_clock::now().time_since_epoch()).count();
    return true;
}
inline bool QueryPerformanceFrequency(PLARGE_INTEGER value)
{
    value->QuadPart = 1000000000;
    return true;
}
using PSTR = char*;
using WCHAR = wchar_t;
using LPCWSTR = const WCHAR*;
using LPWSTR = WCHAR*;
using LRESULT = intptr_t;
using WPARAM = uintptr_t;
using LPARAM = intptr_t;
using HMONITOR = void*;
using HDC = void*;
using PVOID = void*;
using VOID = void;
constexpr DWORD DLL_PROCESS_DETACH = 0, DLL_PROCESS_ATTACH = 1, DLL_THREAD_ATTACH = 2, DLL_THREAD_DETACH = 3;
struct RECT { LONG left, top, right, bottom; };
struct SYSTEMTIME { WORD wYear, wMonth, wDayOfWeek, wDay, wHour, wMinute, wSecond, wMilliseconds; };
inline void GetLocalTime(SYSTEMTIME* value)
{
    timespec ts{};
    clock_gettime(CLOCK_REALTIME, &ts);
    tm date{};
    localtime_r(&ts.tv_sec, &date);
    *value = { WORD(date.tm_year + 1900), WORD(date.tm_mon + 1), WORD(date.tm_wday), WORD(date.tm_mday),
        WORD(date.tm_hour), WORD(date.tm_min), WORD(date.tm_sec), WORD(ts.tv_nsec / 1000000) };
}
constexpr DWORD D3DCOLOR_ARGB(BYTE a, BYTE r, BYTE g, BYTE b)
{
    return (DWORD(a) << 24) | (DWORD(r) << 16) | (DWORD(g) << 8) | b;
}
constexpr DWORD D3DCOLOR_XRGB(BYTE r, BYTE g, BYTE b) { return D3DCOLOR_ARGB(255, r, g, b); }
constexpr DWORD D3DCOLOR_RGBA(BYTE r, BYTE g, BYTE b, BYTE a) { return D3DCOLOR_ARGB(a, r, g, b); }
struct POINT { LONG x, y; };
constexpr DWORD RGB(BYTE r, BYTE g, BYTE b) { return DWORD(r) | (DWORD(g) << 8) | (DWORD(b) << 16); }
struct GUID { DWORD Data1; WORD Data2, Data3; BYTE Data4[8]; };
static_assert(sizeof(GUID) == 16);
inline bool operator==(const GUID& a, const GUID& b) { return !memcmp(&a, &b, sizeof(a)); }
inline LONG InterlockedExchange(volatile LONG* value, LONG replacement)
{
    return __atomic_exchange_n(value, replacement, __ATOMIC_SEQ_CST);
}
const char* GetCommandLine();
#include "synchronization.h"
#include "files.h"
constexpr unsigned CP_UTF8 = 65001;
int MultiByteToWideChar(unsigned cp, unsigned flags, const char* src, int n, wchar_t* dst, int size);
int WideCharToMultiByte(unsigned cp, unsigned flags, const wchar_t* src, int n, char* dst, int size,
    const char* replacement, int* used);

#define MAX_PATH 260
#define _MAX_PATH MAX_PATH
#define _MAX_DRIVE 3
#define _MAX_DIR 256
#define _MAX_FNAME 256
#define _MAX_EXT 256
#define _alloca alloca
#define ZeroMemory(p,n) std::memset(p, 0, n)
#define CopyMemory std::memcpy
#define MoveMemory std::memmove
#define FillMemory(p,n,v) std::memset(p, v, n)
#define _countof(a) (sizeof(a)/sizeof((a)[0]))
#define __forceinline inline __attribute__((always_inline))
#define __declspec_noinline __attribute__((noinline))
#define WINAPI
#define CALLBACK
#define _cdecl
#define _stdcall

inline DWORD GetCurrentProcessId() { return static_cast<DWORD>(::getpid()); }
inline DWORD GetCurrentThreadId() { return static_cast<DWORD>(::gettid()); }
inline DWORD GetTickCount()
{
    using namespace std::chrono;
    return static_cast<DWORD>(duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count());
}
inline DWORD timeGetTime() { return GetTickCount(); }
inline void Sleep(DWORD ms)
{
    if (ms) std::this_thread::sleep_for(std::chrono::milliseconds(ms));
    else std::this_thread::yield();
}
