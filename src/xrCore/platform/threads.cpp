#include "../stdafx.h"
#include "../profiler.h"

namespace
{
struct Worker final : xr::posix::Resource
{
    pthread_t id;
    bool running = false;
    std::timed_mutex lock;
    ~Worker() override { if (running) pthread_detach(id); }
    DWORD wait(DWORD ms) override
    {
        using namespace std::chrono;
        const auto until = steady_clock::now() + milliseconds(ms);
        std::unique_lock guard(lock, std::defer_lock);
        if (ms == INFINITE) guard.lock();
        else if (!guard.try_lock_until(until)) return WAIT_TIMEOUT;
        if (!running) return WAIT_OBJECT_0;
        int status = 0;
        if (ms == INFINITE) status = pthread_join(id, nullptr);
        else if (!ms) status = pthread_tryjoin_np(id, nullptr);
        else
        {
            const auto deadline = duration_cast<nanoseconds>(until.time_since_epoch()).count();
            const timespec ts{ deadline / 1000000000, deadline % 1000000000 };
            status = pthread_clockjoin_np(id, nullptr, CLOCK_MONOTONIC, &ts);
        }
        if (status == EBUSY || status == ETIMEDOUT) return WAIT_TIMEOUT;
        if (status) { errno = status; return WAIT_FAILED; }
        running = false;
        return WAIT_OBJECT_0;
    }
};
struct Start
{
    thread_t* entry;
    std::string name;
    void* args;
};
void* thread_entry(void* param)
{
    std::unique_ptr<Start> start(static_cast<Start*>(param));
    thread_name(start->name.c_str());
    _initialize_cpu_thread();
    PROF_THREAD(start->name.c_str());
    start->entry(start->args);
    return nullptr;
}
}

void thread_name(const char* name)
{
    char label[16];
    strncpy_s(label, name ? name : "xray", _TRUNCATE);
    pthread_setname_np(pthread_self(), label);
}

HANDLE thread_spawn_ex(thread_t* entry, const char* name, unsigned stack, void* arglist)
{
    auto worker = std::make_unique<Worker>();
    auto start = std::make_unique<Start>(Start{entry, name ? name : "xray", arglist});
    pthread_attr_t attr;
    int status = pthread_attr_init(&attr);
    if (status) { errno = status; return nullptr; }
    if (stack) status = pthread_attr_setstacksize(&attr, std::max<size_t>(stack, PTHREAD_STACK_MIN));
    if (!status) status = pthread_create(&worker->id, &attr, thread_entry, start.get());
    pthread_attr_destroy(&attr);
    if (status) { errno = status; return nullptr; }
    start.release();
    worker->running = true;
    return worker.release();
}

void thread_spawn(thread_t* entry, const char* name, unsigned stack, void* arglist)
{
    const auto worker = thread_spawn_ex(entry, name, stack, arglist);
    if (!worker) Debug.do_exit("Unable to create a worker thread");
    CloseHandle(worker);
}
