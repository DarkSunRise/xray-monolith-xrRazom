// Real xrCore with a private VFS root. No game installation, world or display.
#include "stdafx.h"
#include "FS_internal.h"
#include "stream_reader.h"
#include "_thread_types.h"
#include <filesystem>
#include <fstream>
#include <sys/mman.h>

enum Console_mark : int;
bool is_console_mark(Console_mark) { return false; }
void printLuaStack() {}
u32 build_id = 1;
LPCSTR build_date = __DATE__;
LPCSTR get_modded_exes_name() { return "core_test"; }
xr_string get_modded_exes_version_string() { return "test"; }

#define CHECK(expression) do { if (!(expression)) { \
    fprintf(stderr, "%s:%d: %s (%s)\n", __FILE__, __LINE__, #expression, strerror(errno)); \
    std::abort(); } } while (false)

namespace
{
void test_threads()
{
    auto gate = CreateEvent(nullptr, false, false, nullptr);
    CHECK(gate && WaitForSingleObject(gate, 1) == WAIT_TIMEOUT);
    auto worker = thread_spawn_ex([](void* gate) {
        CHECK(WaitForSingleObject(gate, 5000) == WAIT_OBJECT_0);
        Msg("joined worker");
    }, "core test worker", 0, gate);
    CHECK(worker && WaitForSingleObject(worker, 0) == WAIT_TIMEOUT);
    CHECK(SetEvent(gate));
    CHECK(WaitForSingleObject(worker, 5000) == WAIT_OBJECT_0);
    CHECK(WaitForSingleObject(worker, 0) == WAIT_OBJECT_0);
    CHECK(WaitForSingleObject(gate, 0) == WAIT_TIMEOUT);
    CHECK(CloseHandle(worker) && CloseHandle(gate));
    std::atomic_int sum{0};
    xr_parallel_for(0, 1000, [&](int i) { sum += i; });
    CHECK(sum == 499500);
    xr_task_group jobs;
    for (int i = 0; i < 10; ++i) jobs.run([&] { sum++; });
    jobs.wait();
    CHECK(sum == 499510);
}

void test_encoding()
{
    wchar_t text[32]{};
    char utf8[64]{}, legacy[32]{};
    const char name[] = "\xca\xee\xf0\xe4\xee\xed";
    CHECK(MultiByteToWideChar(1251, 0, name, -1, nullptr, 0) == 7);
    CHECK(MultiByteToWideChar(1251, 0, name, -1, text, 32) == 7);
    CHECK(WideCharToMultiByte(CP_UTF8, 0, text, -1, utf8, 64, nullptr, nullptr) == 13);
    CHECK(!strcmp(utf8, "\xd0\x9a\xd0\xbe\xd1\x80\xd0\xb4\xd0\xbe\xd0\xbd"));
    CHECK(MultiByteToWideChar(CP_UTF8, 0, utf8, -1, text, 32) == 7);
    CHECK(WideCharToMultiByte(1251, 0, text, -1, legacy, 32, nullptr, nullptr) == 7);
    CHECK(!memcmp(legacy, name, sizeof(name)));
    CHECK(!MultiByteToWideChar(1251, 0, name, -1, text, 6));
    int used = 0;
    CHECK(WideCharToMultiByte(1251, 0, L"\u03a9", -1, legacy, 32, "?", &used) == 2);
    CHECK(used && !strcmp(legacy, "?"));
}

void test_mapping()
{
    const DWORD page = FS.dwAllocGranularity;
    const DWORD n = page * 5 + 77;
    const char* filename = "data\\mixed\\map.bin";
    HANDLE file = CreateFile(filename, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ,
        nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    CHECK(file != INVALID_HANDLE_VALUE);
    CHECK(!CreateFileMapping(file, nullptr, PAGE_READONLY, 0, 0, nullptr));
    std::vector<u8> data(n);
    for (DWORD i = 0; i < n; ++i) data[i] = u8(i % 251);
    DWORD written = 0;
    CHECK(WriteFile(file, data.data(), n, &written, nullptr) && written == n);
    HANDLE second = CreateFile(filename, GENERIC_WRITE, FILE_SHARE_READ,
        nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    CHECK(second == INVALID_HANDLE_VALUE && GetFileSize(file, nullptr) == n);
    HANDLE mapping = CreateFileMapping(file, nullptr, PAGE_READWRITE, 0, 0, nullptr);
    CHECK(mapping && CloseHandle(file));
    CHECK(!MapViewOfFile(mapping, FILE_MAP_READ, 0, 0, n + 1));
    auto* base = (u8*)MapViewOfFile(mapping, FILE_MAP_ALL_ACCESS, 0, page, page * 2);
    CHECK(base != nullptr);
    base[page] = data[page * 2] = 227;
    {
        CPackReader reader(base, base + 41, page);
        CHECK(!memcmp(reader.pointer(), data.data() + page + 41, page));
    }
    unsigned char resident;
    CHECK(mincore(base + page, page, &resident) == -1 && errno == ENOMEM);
    CStreamReader stream;
    stream.construct(mapping, 33, n - 42, n, page);
    std::vector<u8> copy(page * 3);
    stream.r(copy.data(), copy.size());
    CHECK(!memcmp(copy.data(), data.data() + 33, copy.size()));
    stream.destroy();
    CHECK(CloseHandle(mapping));
    {
        CVirtualFileReader reader(filename);
        CHECK(reader.length() == n && !memcmp(reader.pointer(), data.data(), n));
    }
}
}

int main()
{
    namespace fs = std::filesystem;
    const auto cwd = fs::current_path();
    const auto fixture = cwd / ("core-test-" + std::to_string(getpid()) + "-" + std::to_string(GetTickCount()));
    CHECK(fs::create_directory(fixture));
    fs::current_path(fixture);
    fs::create_directories("data/MiXeD/skip");
    fs::create_directories("appdata/logs");
    std::ofstream("data/MiXeD/Test.LTX") << "[zone]\r\nsize = 71\r\n";
    std::ofstream("data/MiXeD/skip/.xrignore") << "";
    std::ofstream("data/MiXeD/skip/child") << "ignored";
    std::ofstream("fixture.ltx") <<
        "$app_data_root$ = true| false| $fs_root$| appdata\\\r\n"
        "$logs$ = true| false| $app_data_root$| logs\\\r\n"
        "$game_data$ = true| false| $fs_root$| data\\\r\n"
        "$game_config$ = true| false| $game_data$| mixed\\\r\n";
    Debug._initialize(true);
    Core._initialize("core_test", nullptr, TRUE, "fixture.ltx");
    CHECK(FS.exist("$game_data$", "mixed\\test.ltx"));
    CHECK(!FS.exist("$game_data$", "mixed\\skip\\child"));
    {
        auto* reader = FS.r_open("$game_config$", "test.ltx");
        CHECK(reader);
        CInifile config(reader, "");
        CHECK(config.r_u32("zone", "size") == 71);
        FS.r_close(reader);
    }
    test_threads();
    test_encoding();
    test_mapping();
    for (int i = 0; i < 1000; ++i) Msg("flush sequence %d", i);
    const auto log = xr::posix::path(xrLogger::GetLogPath());
    Core._destroy();
    Debug._destroy();
    std::ifstream input(log);
    std::string records((std::istreambuf_iterator<char>(input)), {});
    CHECK(records.find("flush sequence 999") != std::string::npos);
    fs::current_path(cwd);
    fs::remove_all(fixture);
    puts("PASS xrCore VFS/INI, mmap, archive windows, UTF-8/CP1251, workers, log shutdown");
}
