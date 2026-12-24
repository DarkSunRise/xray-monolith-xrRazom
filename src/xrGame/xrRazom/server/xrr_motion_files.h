#pragma once

#include "xrr_content_profile.h"
#include <atomic>
#include <memory>

namespace xrr_simulation
{
// All skeletons sharing the same external OMF share its clip index. The
// backing file stays mapped until the motion container drops the last use.
// Only the first pose request decodes the original keys for that clip.
class MotionFile
{
    struct Clip
    {
        void* data = nullptr;
        u32 bytes = 0;
        u32 frames = 0;
        std::atomic<bool> ready{false};
        MotionVec tracks;
    };

    std::shared_ptr<IReader> mapping;
    std::unique_ptr<Clip[]> clips;
    accel_map bones;
    u32 count = 0;
    xrSRWLock gate;

    static void read_track(IReader& input, CMotion& m, u32 frames)
    {
        R_ASSERT2(input.elapsed() > 0, "missing OMF bone track");
        m.set_count(frames);
        m.set_flags(input.r_u8());
        const bool fixed = m.test_flag(flRKeyAbsent);
        const bool translations = m.test_flag(flTKeyPresent);
        const bool wide = m.test_flag(flTKey16IsBit);
        const size_t rotation = fixed ? sizeof(CKeyQR) : sizeof(u32) + frames * sizeof(CKeyQR);
        const size_t position = translations ?
            sizeof(u32) + frames * (wide ? sizeof(CKeyQT16) : sizeof(CKeyQT8)) + sizeof(Fvector) : 0;
        R_ASSERT2(rotation + position + sizeof(Fvector) <= size_t(input.elapsed()), "short OMF bone track");

        const u32 qr = fixed ? crc32(input.pointer(), sizeof(CKeyQR)) : input.r_u32();
        const u32 keys = fixed ? 1 : frames;
        m._keysR.create(qr, keys, static_cast<CKeyQR*>(input.pointer()));
        input.advance(int(keys * sizeof(CKeyQR)));
        if (translations)
        {
            const u32 qt = input.r_u32();
            if (wide)
                m._keysT16.create(qt, frames, static_cast<CKeyQT16*>(input.pointer()));
            else
                m._keysT8.create(qt, frames, static_cast<CKeyQT8*>(input.pointer()));
            input.advance(int(frames * (wide ? sizeof(CKeyQT16) : sizeof(CKeyQT8))));
            input.r_fvector3(m._sizeT);
        }
        input.r_fvector3(m._initT);
    }

    MotionVec& tracks(u16 id)
    {
        VERIFY(id < count);
        Clip& clip = clips[id];
        if (!clip.ready.load(std::memory_order_acquire))
        {
            xrSRWLockGuard guard(&gate);
            if (!clip.ready.load(std::memory_order_relaxed))
            {
                IReader input(clip.data, int(clip.bytes));
                clip.tracks.resize(bones.size());
                for (auto& m : clip.tracks) read_track(input, m, clip.frames);
                clip.ready.store(true, std::memory_order_release);
                ContentProfile::decoded_clips.fetch_add(1, std::memory_order_relaxed);
                ContentProfile::decoded_key_bytes.fetch_add(clip.bytes, std::memory_order_relaxed);
            }
        }
        return clip.tracks;
    }

public:
    static bool verifying()
    {
        static const bool enabled = xrr_server_has_flag("-s3_verify_motions");
        return enabled;
    }

    static bool attach(motions_value& value, const std::shared_ptr<IReader>& file,
                       IReader& source, u32 n, vecBones& skeleton, const U16Vec& remap)
    {
        if (!no_device() || !file || !n || n >= 0x3fff || xrr_server_has_flag("-s3_eager_motions"))
            return false;

        // A compressed file or a compressed subchunk has separate temporary
        // storage. Leave both on the normal eager path, as well as tiny OMFs.
        const auto address = [](IReader& r) { return uintptr_t(r.pointer()) - r.tell(); };
        const auto begin = address(source);
#ifdef __linux__
        if (!file->file_mapped() || file->length() < 64 * 1024 || begin < address(*file) ||
            begin + source.length() > address(*file) + file->length())
            return false;
#else
        MEMORY_BASIC_INFORMATION region{};
        if (file->length() < 64 * 1024 || begin < address(*file) ||
            begin + source.length() > address(*file) + file->length() ||
            !VirtualQuery(source.pointer(), &region, sizeof(region)) || region.Type != MEM_MAPPED)
            return false;
#endif

        auto library = std::make_shared<MotionFile>();
        for (u16 i = 0; i < remap.size(); ++i)
        {
            if (remap[i] >= skeleton.size()) return false;
            const auto& name = skeleton[remap[i]]->name;
            if (!library->bones.emplace(name, i).second) return false;
        }
        if (library->bones.empty() || library->bones.size() != skeleton.size()) return false;

        // Keep the original cursor untouched for fallback and the independent
        // eager verification pass. We only need the name and frame count here.
        IReader cursor(reinterpret_cast<void*>(begin), source.length());
        library->clips.reset(new Clip[n]);
        u64 bytes = 0;
        for (u32 id = 0; id < n; ++id)
        {
            BOOL compressed = FALSE;
            const u32 size = cursor.find_chunk(id + 1, &compressed);
            if (compressed || size < 6 || cursor.elapsed() < 0 || size > u32(cursor.elapsed())) return false;
            const auto* start = static_cast<const char*>(cursor.pointer());
            const auto* end = static_cast<const char*>(memchr(start, 0, size - sizeof(u32)));
            if (!end || end - start >= 128) return false;
            cursor.advance(int(end - start + 1));
            auto& clip = library->clips[id];
            clip.frames = cursor.r_u32();
            if (!clip.frames || clip.frames > 0xffffff) return false;
            clip.data = cursor.pointer();
            clip.bytes = size - u32(end - start + 1) - sizeof(u32);
            if (clip.bytes < skeleton.size() * (1 + sizeof(CKeyQR) + sizeof(Fvector))) return false;
            bytes += clip.bytes;
        }
        library->mapping = file;
        library->count = n;
        value.mapped = std::move(library);
        ContentProfile::indexed_clips.fetch_add(n, std::memory_order_relaxed);
        ContentProfile::indexed_key_bytes.fetch_add(bytes, std::memory_order_relaxed);
        return true;
    }

    u16 bone(const shared_str& name) const
    {
        const auto it = bones.find(name);
        R_ASSERT2(it != bones.end(), "missing OMF bone");
        return it->second;
    }

    float length(u16 clip) const
    {
        VERIFY(clip < count);
        return float(clips[clip].frames) * SAMPLE_SPF;
    }

    CMotion* sample(u16 clip, u16 bone_id) { return &tracks(clip).at(bone_id); }

    void verify(motions_value& owner)
    {
        for (const auto& entry : bones)
        {
            auto* eager = owner.bone_motions(entry.first);
            R_ASSERT(eager && eager->size() == count);
            for (u16 id = 0; id < count; ++id)
            {
                CMotion& a = eager->at(id);
                CMotion& b = *sample(id, entry.second);
                // The shared block container compares all bytes before
                // interning a key array. Identical references are exact.
                R_ASSERT2(a.get_count() == b.get_count() && a.GetLength() == length(id) &&
                    a.test_flag(0xff) == b.test_flag(0xff) && a._keysR.equal(b._keysR) &&
                    a._keysT8.equal(b._keysT8) && a._keysT16.equal(b._keysT16) &&
                    !memcmp(&a._initT, &b._initT, sizeof(Fvector)) &&
                    (!a.test_flag(flTKeyPresent) || !memcmp(&a._sizeT, &b._sizeT, sizeof(Fvector))),
                    "indexed OMF differs from eager loader");
            }
        }
        ContentProfile::verified_tracks.fetch_add(u64(count) * bones.size(), std::memory_order_relaxed);
        owner.m_motions.clear();
    }
};
}
