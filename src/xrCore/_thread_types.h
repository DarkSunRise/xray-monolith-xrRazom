#pragma once

#if defined(__linux__)
#include <oneapi/tbb/concurrent_unordered_map.h>
#include <oneapi/tbb/concurrent_vector.h>
#include <oneapi/tbb/parallel_for.h>
#include <oneapi/tbb/parallel_for_each.h>
#include <oneapi/tbb/parallel_sort.h>
#include <oneapi/tbb/task_group.h>
namespace xr_tasks = oneapi::tbb;
#else
#include <ppl.h>
#include <concurrent_unordered_map.h>
#include <concurrent_vector.h>
namespace xr_tasks = concurrency;
#endif
#include <atomic>
#include <functional>
#include <algorithm>
#include <iterator>
#include <type_traits>

template <typename T> class xalloc;

// Atomic types
using xr_atomic_u32 = std::atomic_uint32_t;
using xr_atomic_s32 = std::atomic_int;
using xr_atomic_bool = std::atomic_bool;

// Tasks Redefinition
#if defined(XRCORE_PROFILER) && defined(PROFILER_OPTICK) && XRCORE_PROFILER == PROFILER_OPTICK
#include "profiler.h"
#define XR_PROFILER_WORKERS

// Registers each pool worker with the profiler before it runs an engine task
class xr_task_group : public xr_tasks::task_group
{
public:
	template <typename Function>
	void run(const Function& Func)
	{
		xr_tasks::task_group::run([Func]() { ::xrProfiler::RegisterWorker(); Func(); });
	}
};
#else
using xr_task_group = xr_tasks::task_group;
#endif

template <typename T, typename U>
using xr_concurrent_unordered_map = xr_tasks::concurrent_unordered_map<T, U>;

template <typename T, typename allocator = xalloc<T>>
using xr_concurrent_vector = xr_tasks::concurrent_vector<T, allocator>;

template<typename BlockRangeType, typename Body>
inline void xr_parallel_for(BlockRangeType Begin, BlockRangeType End, Body Functor)
{
#ifdef XR_PROFILER_WORKERS
	xr_tasks::parallel_for(Begin, End, [&Functor](BlockRangeType i) { ::xrProfiler::RegisterWorker(); Functor(i); });
#else
	xr_tasks::parallel_for(Begin, End, Functor);
#endif
}

template<typename Index, typename Body>
inline void xr_parallel_foreach(Index Begin, Index End, Body Functor)
{
#ifdef XR_PROFILER_WORKERS
	xr_tasks::parallel_for_each(Begin, End, [&Functor](auto&& v) { ::xrProfiler::RegisterWorker(); Functor(v); });
#else
	xr_tasks::parallel_for_each(Begin, End, Functor);
#endif
}
// Helper to deduce the value type for the default predicate
template <typename RandomIt>
using IterValueT = typename std::iterator_traits<RandomIt>::value_type;

// Helper to check if an iterator is Random Access
template <typename It>
using IsRandomAccess = std::is_base_of<
    std::random_access_iterator_tag,
    typename std::iterator_traits<It>::iterator_category
>;

// PPL behaviour - fallback to std::sort if chunk size < 2048 and cores < 2
template<typename RandomIt, typename P = std::less<IterValueT<RandomIt>>>
inline void xr_parallel_sort(RandomIt first, RandomIt last, P pred = {})
{
#ifdef XR_PROFILER_WORKERS
    xr_tasks::parallel_sort(first, last, [pred](const IterValueT<RandomIt>& a, const IterValueT<RandomIt>& b) { ::xrProfiler::RegisterWorker(); return pred(a, b); });
#else
    xr_tasks::parallel_sort(first, last, pred);
#endif
}
