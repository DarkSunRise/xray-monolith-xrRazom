#pragma once
#include <pthread.h>
#include <shared_mutex>
#include <chrono>
#include <condition_variable>
#include <memory>
#include <mutex>
#include <new>
#include <limits>
#include <thread>
#include <cassert>
#include <cerrno>

using CRITICAL_SECTION = pthread_mutex_t;
inline void InitializeCriticalSection(CRITICAL_SECTION* cs)
{
    pthread_mutexattr_t attr;
    pthread_mutexattr_init(&attr);
    pthread_mutexattr_settype(&attr, PTHREAD_MUTEX_RECURSIVE);
    int status = pthread_mutex_init(cs, &attr);
    pthread_mutexattr_destroy(&attr);
    if (status) std::terminate();
}
inline void DeleteCriticalSection(CRITICAL_SECTION* cs) { pthread_mutex_destroy(cs); }
inline void EnterCriticalSection(CRITICAL_SECTION* cs) { if (pthread_mutex_lock(cs)) std::terminate(); }
inline void LeaveCriticalSection(CRITICAL_SECTION* cs) { if (pthread_mutex_unlock(cs)) std::terminate(); }
inline bool TryEnterCriticalSection(CRITICAL_SECTION* cs) { return !pthread_mutex_trylock(cs); }

using SRWLOCK = std::shared_mutex;
inline void AcquireSRWLockExclusive(SRWLOCK* cs) { cs->lock(); }
inline void AcquireSRWLockShared(SRWLOCK* cs) { cs->lock_shared(); }
inline bool TryAcquireSRWLockExclusive(SRWLOCK* cs) { return cs->try_lock(); }
inline bool TryAcquireSRWLockShared(SRWLOCK* cs) { return cs->try_lock_shared(); }
inline void ReleaseSRWLockExclusive(SRWLOCK* cs) { cs->unlock(); }
inline void ReleaseSRWLockShared(SRWLOCK* cs) { cs->unlock_shared(); }

inline constexpr DWORD INFINITE = 0xffffffffu;
inline constexpr DWORD WAIT_FAILED = 0xffffffffu;
inline constexpr DWORD WAIT_OBJECT_0 = 0;
inline constexpr DWORD WAIT_TIMEOUT = 258;
#define INVALID_HANDLE_VALUE reinterpret_cast<HANDLE>(intptr_t(-1))

namespace xr::posix
{
struct Resource
{
    virtual ~Resource() = default;
    virtual DWORD wait(DWORD) { errno = EBADF; return WAIT_FAILED; }
};

// A spawned thread can outlive its handle. The waiter and the worker
// share just the notification, never the handle's storage.
class Signal
{
    const bool manual;
    bool signaled;
    std::mutex lock;
    std::condition_variable changed;
public:
    Signal(bool manual, bool set) : manual(manual), signaled(set) {}
    void set()
    {
        std::lock_guard guard(lock);
        signaled = true;
        if (manual) changed.notify_all();
        else changed.notify_one();
    }
    void reset()
    {
        std::lock_guard guard(lock);
        signaled = false;
    }
    DWORD wait(DWORD ms)
    {
        std::unique_lock guard(lock);
        auto ready = [this] { return signaled; };
        if (ms == INFINITE) changed.wait(guard, ready);
        else if (!changed.wait_for(guard, std::chrono::milliseconds(ms), ready)) return WAIT_TIMEOUT;
        if (!manual) signaled = false;
        return WAIT_OBJECT_0;
    }
};

struct Event final : Resource
{
    std::shared_ptr<Signal> state;
    Event(bool manual, bool set) : state(std::make_shared<Signal>(manual, set)) {}
    DWORD wait(DWORD ms) override { return state->wait(ms); }
};
}

inline bool CloseHandle(HANDLE h)
{
    if (!h || h == INVALID_HANDLE_VALUE) return false;
    delete static_cast<xr::posix::Resource*>(h);
    return true;
}
inline HANDLE CreateEvent(void*, bool manual, bool initial, const char* name)
{
    if (name && *name) { errno = ENOTSUP; return nullptr; }
    return new xr::posix::Event(manual, initial);
}
inline bool SetEvent(HANDLE h)
{
    if (!h || h == INVALID_HANDLE_VALUE) return false;
    static_cast<xr::posix::Event*>(h)->state->set();
    return true;
}
inline bool ResetEvent(HANDLE h)
{
    if (!h || h == INVALID_HANDLE_VALUE) return false;
    static_cast<xr::posix::Event*>(h)->state->reset();
    return true;
}
inline DWORD WaitForSingleObject(HANDLE h, DWORD ms)
{
    if (!h || h == INVALID_HANDLE_VALUE) return WAIT_FAILED;
    return static_cast<xr::posix::Resource*>(h)->wait(ms);
}
