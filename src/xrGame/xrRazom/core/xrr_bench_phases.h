#pragma once

// Dedicated QA only. The main thread opens the sample before FrameMove and
// closes it after secondary_tasks.wait(). Each slot has a single writer during
// the parallel part, including when PPL runs a worker on the calling thread.
namespace xrr::bench
{
    enum Slot : unsigned
    {
        Main, Wait, LevelFrame, Network, Correction, Objects, Scripts, SchedulerRT,
        Bones, PeerScan, Game, Scheduler, Parallel, FrameMT, Physics, LuaGC,
        Work, CorrectionActors, CorrectionSteps, PhysicsSteps, Skeletons, SlotCount
    };

    inline bool active = false;
    inline u64 frame[SlotCount] = {};

    inline void begin_frame()
    {
        for (auto& value : frame) value = 0;
        active = true;
    }

    struct Scope
    {
        const Slot slot;
        const u64 start;
        // CPU::QPC also increments a shared, non-atomic debug counter.
        static u64 stamp()
        {
            LARGE_INTEGER value;
            QueryPerformanceCounter(&value);
            return u64(value.QuadPart);
        }
        explicit Scope(Slot id) : slot(id), start(active ? stamp() : 0) {}
        ~Scope() { if (start) frame[slot] += stamp() - start; }
    };

    // Work is the device's busy wall time. Main (FrameMove) and Wait (join)
    // are disjoint parts of Work. Level and RT run inside Main. Bones and Game
    // can overlap each other and Wait. Their children must not be added again.
    // Physics is in FrameMT with mtPhysics, otherwise in Main. Script commands
    // can run on the level thread or in the parallel queue. Counts and times
    // are per frame, including zeros on frames with no pass.
    inline void sample(u32 now, u32 frames, u32 work_us, bool report)
    {
        struct Stat { u64 sum, peak; };
        static Stat window[SlotCount] = {};
        frame[Work] = work_us;
        for (unsigned i = 0; i < SlotCount; ++i)
        {
            Stat& stat = window[i];
            if (frames == 1) stat = {};
            stat.sum += frame[i];
            if (stat.peak < frame[i]) stat.peak = frame[i];
        }
        if (!report) return;

        static constexpr const char* names[] = {
            "main", "wait", "level", "net", "crpr", "objects", "scripts", "rt",
            "bones", "scan", "game", "sched", "par", "mt", "ph", "gc",
            "work", "crpr_actors", "crpr_steps", "ph_steps", "skeletons"
        };
        static_assert(_countof(names) == SlotCount);
        const double tick_us = 1000000.0 / double(CPU::qpc_freq);
        string2048 data;
        int used = 0;
        for (unsigned i = 0; i < SlotCount; ++i)
        {
            const Stat& stat = window[i];
            const double scale = i < Work ? tick_us : 1.0;
            const double avg = double(stat.sum) * scale / frames;
            const double peak = double(stat.peak) * scale;
            used += xr_sprintf(data + used, sizeof(data) - used,
                i <= Work ? " %s_us=%.0f %s_max_us=%.0f" : " %s=%.2f %s_max=%.0f",
                names[i], avg, names[i], peak);
        }
        Msg("[s3cpu] ms=%u frames=%u%s", now, frames, data);
    }
}
