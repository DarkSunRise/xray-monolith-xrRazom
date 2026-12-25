#include "../stdafx.h"
#include <execinfo.h>
#include <fstream>
#include <sys/sysinfo.h>
#include <fcntl.h>
#include <signal.h>
#include <atomic>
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
// S3_CRASH names a file of its own: physics and libraries write to stderr all the time.
static int crash_file = STDERR_FILENO;
void LogStackTrace(LPCSTR header)
{
    if (header) dprintf(crash_file, "%s\n", header);
    void* frames[64];
    int count = backtrace(frames, 64);
    backtrace_symbols_fd(frames, count, crash_file);
}

namespace
{
std::atomic_flag reported = ATOMIC_FLAG_INIT;
// The first reason is the real one. abort() after a fatal error must not add another stack.
void report_crash(LPCSTR reason)
{
    if (!reported.test_and_set()) LogStackTrace(reason);
}
// Only calls that are allowed in a signal handler, and the coordinator keeps what they write.
void on_crash(int signal)
{
    report_crash(signal == SIGSEGV ? "FATAL ERROR: SIGSEGV" : signal == SIGFPE ? "FATAL ERROR: SIGFPE" :
        signal == SIGILL ? "FATAL ERROR: SIGILL" : signal == SIGBUS ? "FATAL ERROR: SIGBUS" : "FATAL ERROR: SIGABRT");
    // SA_RESETHAND: the second time ends the process the usual way, with the right code and a core if wanted.
    raise(signal);
}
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
    report_crash(message);
    Msg("! FATAL ERROR\n%s", message);
    xrLogger::FlushLog();
    if (handler) handler();
    std::abort();
}
void xrDebug::do_exit(const std::string& message)
{
    dprintf(crash_file, "%s\n", message.c_str());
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
        catch (const std::exception& e) { dprintf(crash_file, "%s\n", e.what()); }
        catch (...) { dprintf(crash_file, "Unhandled exception\n"); }
    }
    report_crash("terminate");
    std::abort();
}
std::terminate_handler old_terminate = nullptr;
}

void xrDebug::_initialize(const bool&)
{
    if (old_terminate) return;
    old_terminate = std::set_terminate(report_termination);
    if (const char* path = std::getenv("S3_CRASH"))
        if (const int file = open(path, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644); file >= 0) crash_file = file;
    void* frame;
    backtrace(&frame, 1);  // the first call loads a library, which a handler may not do
    static char stack[64 * 1024];  // an overflown stack has no room for the handler
    stack_t other{};
    other.ss_sp = stack;
    other.ss_size = sizeof(stack);
    sigaltstack(&other, nullptr);
    struct sigaction crash{};
    crash.sa_handler = on_crash;
    crash.sa_flags = SA_RESETHAND | SA_ONSTACK;
    for (int signal : {SIGSEGV, SIGFPE, SIGILL, SIGBUS, SIGABRT}) sigaction(signal, &crash, nullptr);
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
