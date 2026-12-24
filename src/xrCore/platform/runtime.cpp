#include "../stdafx.h"
#include <execinfo.h>
#include <fstream>
#include <sys/sysinfo.h>
#include <signal.h>
#include <exception>

const char* GetCommandLine()
{
    static const std::string args = [] {
        std::ifstream file("/proc/self/cmdline", std::ios::binary);
        std::string value((std::istreambuf_iterator<char>(file)), {});
        if (!value.empty() && !value.back()) value.pop_back();
        std::replace(value.begin(), value.end(), '\0', ' ');
        return value;
    }();
    return args.c_str();
}

string_path g_bug_report_file{};
namespace crash_saving
{
void (*save_impl)() = nullptr;
BOOL enabled = FALSE;
}

#include "../os_clipboard.h"
namespace os_clipboard
{
// Windowless processes have no access to the user's desktop clipboard.
void copy_to_clipboard(LPCSTR) {}
void paste_from_clipboard(LPSTR output, u32 const& size) { if (output && size) output[0] = 0; }
void update_clipboard(LPCSTR) {}
}

xrDebug Debug;
void LogStackTrace(LPCSTR header)
{
    if (header) dprintf(STDERR_FILENO, "%s\n", header);
    void* frames[64];
    int count = backtrace(frames, 64);
    backtrace_symbols_fd(frames, count, STDERR_FILENO);
}

void xrDebug::gather_info(const char* expression, const char* description, const char* argument0,
    const char* argument1, const char* file, int line, const char* function, LPSTR out, unsigned size)
{
    auto safe = [](const char* text) { return text ? text : ""; };
    std::snprintf(out, size, "%s:%d %s\n%s\n%s\n%s\n%s", safe(file), line, safe(function),
        safe(expression), safe(description), safe(argument0), safe(argument1));
}
void xrDebug::backend(const char* expression, const char* description, const char* argument0,
    const char* argument1, const char* file, int line, const char* function, bool&)
{
    char message[4096];
    gather_info(expression, description, argument0, argument1, file, line, function, message, sizeof(message));
    LogStackTrace(message);
    std::fflush(stderr);
    if (handler) handler();
    std::abort();
}
void xrDebug::do_exit(const std::string& message)
{
    std::fprintf(stderr, "%s\n", message.c_str());
    std::_Exit(EXIT_FAILURE);
}
LPCSTR xrDebug::error2string(long code) { return std::strerror(int(code)); }

namespace
{
void report_termination()
{
    if (auto active = std::current_exception())
    {
        try { std::rethrow_exception(active); }
        catch (const std::exception& e) { std::fprintf(stderr, "%s\n", e.what()); }
        catch (...) { std::fprintf(stderr, "Unhandled exception\n"); }
    }
    LogStackTrace("terminate");
    std::abort();
}
std::terminate_handler old_terminate = nullptr;
}

void xrDebug::_initialize(const bool&)
{
    if (!old_terminate) old_terminate = std::set_terminate(report_termination);
}
void xrDebug::_destroy()
{
    if (old_terminate) std::set_terminate(std::exchange(old_terminate, nullptr));
}

void debug_on_thread_spawn()
{
    // Keep a broken connection local to its writer.
    sigset_t signals;
    sigemptyset(&signals);
    sigaddset(&signals, SIGPIPE);
    pthread_sigmask(SIG_BLOCK, &signals, nullptr);
}

void vminfo(size_t* available, size_t* reserved, size_t* committed)
{
    struct sysinfo info{};
    sysinfo(&info);
    std::ifstream stat("/proc/self/statm");
    size_t pages = 0, resident = 0;
    stat >> pages >> resident;
    const size_t page = sysconf(_SC_PAGE_SIZE);
    *available = info.freeram * info.mem_unit;
    *reserved = (pages - std::min(pages, resident)) * page;
    *committed = resident * page;
}
void log_vminfo()
{
    size_t available, reserved, resident;
    vminfo(&available, &reserved, &resident);
    Msg("* [linux] free[%zu K], non-resident[%zu K], RSS[%zu K]",
        available / 1024, reserved / 1024, resident / 1024);
}
size_t xrMemory::mem_usage(bool)
{
    const auto stats = mallinfo2();
    return stats.uordblks + stats.hblkhd;
}

// Windows groups cores by class and pins the process to some of them. On Linux
// the scheduler, or whoever starts the process, decides that.
void CPU::DetectTopology(_processor_info&) {}
void CPU::LogTopology(const _processor_info&) {}
void CPU::ApplyAffinity(_processor_info&, bool) {}
unsigned CPU::GetProcessThreadCount() { return CPU::ID.n_threads; }
