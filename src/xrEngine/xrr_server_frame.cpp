#include "stdafx.h"
#include "xrr_server_frame.h"
#include <thread>
#include "render.h"
#include "xrRazom/core/xrr_server_mode.h"

extern int ps_framelimiter;

// Measure completed render submissions separately from the world tick counter.
// The bootstrap menu, level loading and precache also advance the game.
static u32 s3_render_submissions = 0;

#if defined(STATIC_RENDERER_R4)
u32 xrr_server_light_avatars(IRenderable** out, u32 capacity);
u32 xrr_server_light_pass(IRenderable* const* avatars, u32 count, float& min_l, float& max_l);

static void s3_light_tick(u32 now)
{
	using namespace std::chrono;
	static u32 since = now, frames = 0;
	static double total_us = 0, peak_us = 0;
	const auto start = steady_clock::now();
	IRenderable* avatars[S3_SERVER_PEERS];
	const u32 alive = xrr_server_light_avatars(avatars, u32(_countof(avatars)));
	float min_l = 1.f, max_l = 0.f;
	const u32 sampled = xrr_server_light_pass(avatars, alive, min_l, max_l);
	const double us = duration<double, std::micro>(steady_clock::now() - start).count();
	total_us += us;
	peak_us = _max(peak_us, us);
	++frames;
	if (now - since < 3000) return;

	// Counts and brightness describe this frame. Timings cover the interval.
	Msg("[s3light] ms=%u alive=%u sampled=%u frames=%u avg_us=%.1f max_us=%.1f min_l=%.4f max_l=%.4f",
		now, alive, sampled, frames, total_us / frames, peak_us, sampled ? min_l : -1.f, sampled ? max_l : -1.f);
	since = now;
	frames = 0;
	total_us = peak_us = 0;
}
#endif

// Windows ignores timeBeginPeriod of a process without a visible window, and a
// plain sleep then ends on a 15.6 ms step: 32 ticks a second in place of 40.
static void s3_wait_for_tick(std::chrono::steady_clock::time_point tick_start, std::chrono::microseconds period)
{
	using namespace std::chrono;
#ifdef _WIN32
	static const HANDLE timer = CreateWaitableTimerExW(nullptr, nullptr, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS);
	R_ASSERT(timer);
#endif
	// The next tick is due a period after the last one was, so a late wake-up is made up for.
	static steady_clock::time_point due;
	due = _max(due + period, tick_start);
	if (due > tick_start + period) due = tick_start + period;
	const auto left = duration_cast<nanoseconds>(due - steady_clock::now()).count();
	if (left <= 0) return;
#ifdef _WIN32
	LARGE_INTEGER relative;
	relative.QuadPart = -(left / 100);
	SetWaitableTimer(timer, &relative, 0, nullptr, nullptr, FALSE);
	WaitForSingleObject(timer, INFINITE);
#else
	std::this_thread::sleep_until(due);
#endif
}

void xrr_server_frame_submitted() { ++s3_render_submissions; }
u32  xrr_server_submissions() { return s3_render_submissions; }

// Windowless menu and travel frames have no monitor refresh rate. Use the
// same waitable timer as gameplay, without recording an extra world tick.
void xrr_server_idle_frame(std::chrono::steady_clock::time_point tick_start)
{
	const int hz = ps_framelimiter > 0 ? ps_framelimiter : 60;
	s3_wait_for_tick(tick_start, std::chrono::microseconds(1000000 / hz));
}

void xrr_server_frame_end(std::chrono::steady_clock::time_point tick_start, u32 submitted_before)
{
	static u32 ticks = 0, paused_ticks = 0, submissions = 0, last_log_ms = 0;
	static bool was_paused = false;
	const bool paused = !!Device.Paused();
	++ticks;
	paused_ticks += paused ? 1u : 0u;
	submissions += s3_render_submissions - submitted_before;
	const u32 now = GetTickCount();
	if (ticks == 1 || paused != was_paused || now - last_log_ms >= 10000)
	{
#ifdef _WIN32
		const bool visible = Device.m_hWnd && IsWindowVisible(Device.m_hWnd);
#else
		constexpr bool visible = false;
#endif
		Msg("[s3server] render world_ticks=%u paused_ticks=%u submitted=%u paused=%d visible=%d",
			ticks, paused_ticks, submissions, int(paused), int(visible));
		xrLogger::FlushLog();
		last_log_ms = now;
		was_paused = paused;
	}
	if (xrr_server_benchmark())
	{
#if defined(STATIC_RENDERER_R4)
		static const bool lighting = xrr_server_has_flag("-s3_lighting");
		if (lighting && !paused) s3_light_tick(now);
#endif
		using namespace std::chrono;
		static auto prev = tick_start;
		const auto period = duration_cast<microseconds>(tick_start - prev).count();
		const auto busy = duration_cast<microseconds>(steady_clock::now() - tick_start).count();
		prev = tick_start;
		xrr_server_load_tick(u32(period), u32(busy), paused);
	}
	// Avoid ECO_RENDER's busy wait while preserving the network frame pump.
	const int hz = paused ? 10 : (ps_framelimiter > 0 ? ps_framelimiter : 40);
	s3_wait_for_tick(tick_start, std::chrono::microseconds(1000000 / hz));
}
