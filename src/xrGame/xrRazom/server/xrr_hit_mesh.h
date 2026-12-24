#pragma once

#include "xrr_headless.h"
#include "xrr_stored_media.h"
#include "xrr_content_profile.h"
#include "../../../xrEngine/bone.h"
#include <atomic>

namespace xrr_simulation
{
// Match the original OGF precision. Normals, tangents, bitangents and UVs
// are consumed by drawing and wallmarks. The game uses P, bone IDs and all
// original weights. Do not quantize or normalize any of them.
#pragma pack(push, 2)
template <unsigned N> struct HitPoint
{
    Fvector position;
    u16 bones[N];
    float weights[N - 1];
};

template <> struct HitPoint<1>
{
    Fvector position;
    u32 bones[1];
};
#pragma pack(pop)

static_assert(sizeof(HitPoint<1>) == media::vertex_size[1] && sizeof(HitPoint<2>) == media::vertex_size[2] &&
              sizeof(HitPoint<3>) == media::vertex_size[3] && sizeof(HitPoint<4>) == media::vertex_size[4]);

template <unsigned N, class Vertex>
struct HitView
{
    using Full = Vertex;
    const HitPoint<N>* points;

    // Bind the original engine's get_pos_bones overload on demand.
    Vertex operator[](size_t i) const
    {
        const auto& src = points[i];
        Vertex v{};
        v.P = src.position;
        if constexpr (N == 1) v.matrix = src.bones[0];
        else if constexpr (N == 2)
        {
            v.matrix0 = src.bones[0];
            v.matrix1 = src.bones[1];
            v.w = src.weights[0];
        }
        else
        {
            memcpy(v.m, src.bones, sizeof(v.m));
            memcpy(v.w, src.weights, sizeof(v.w));
        }
        return v;
    }
};

class HitMesh
{
    ref_smem<u8> storage;
    u8 links = 0;
    inline static std::atomic<u64> input{0}, output{0}, verified{0};
    inline static std::atomic<u64> stored{0};

    template <unsigned N, class Vertex>
    HitView<N, Vertex> view() const
    {
        return {reinterpret_cast<const HitPoint<N>*>(*storage)};
    }

    template <unsigned N, class Vertex>
    static bool same(const Vertex& a, const Vertex& b)
    {
        if (memcmp(&a.P, &b.P, sizeof(a.P))) return false;
        if constexpr (N == 1) return a.matrix == b.matrix;
        else if constexpr (N == 2)
            return a.matrix0 == b.matrix0 && a.matrix1 == b.matrix1 && !memcmp(&a.w, &b.w, sizeof(a.w));
        else return !memcmp(a.m, b.m, sizeof(a.m)) && !memcmp(a.w, b.w, sizeof(a.w));
    }

public:
    explicit operator bool() const { return links != 0; }

    template <unsigned N, class Vertex>
    bool load(const Vertex* src, u32 count)
    {
        if (!no_device() || !count) return false;
        static const bool stock = xrr_server_has_flag("-s3_full_vertices");
        if (stock) return false;
        static_assert(sizeof(Vertex) == sizeof(HitPoint<N>) + 44);
        xr_vector<HitPoint<N>> buffer(count);
        for (u32 i = 0; i < count; ++i)
        {
            const Vertex& v = src[i];
            auto& dst = buffer[i];
            dst.position = v.P;
            if constexpr (N == 1) dst.bones[0] = v.matrix;
            else if constexpr (N == 2)
            {
                dst.bones[0] = v.matrix0;
                dst.bones[1] = v.matrix1;
                dst.weights[0] = v.w;
            }
            else
            {
                memcpy(dst.bones, v.m, sizeof(dst.bones));
                memcpy(dst.weights, v.w, sizeof(dst.weights));
            }
        }
        const u32 bytes = count * sizeof(HitPoint<N>);
        storage.create(ContentProfile::geometry(buffer.data(), bytes, N, count), bytes,
            reinterpret_cast<u8*>(buffer.data()));
        links = N;
        static const bool verify = xrr_server_has_flag("-s3_verify_vertices");
        if (verify)
        {
            const auto saved = view<N, Vertex>();
            for (u32 i = 0; i < count; ++i) R_ASSERT(same<N>(src[i], saved[i]));
            verified.fetch_add(count, std::memory_order_relaxed);
        }
        static const bool profile = xrr_server_has_flag("-s3_profile");
        if (profile)
        {
            input.fetch_add(count * sizeof(Vertex), std::memory_order_relaxed);
            output.fetch_add(bytes, std::memory_order_relaxed);
        }
        return true;
    }

    template <class Fn>
    decltype(auto) visit(Fn fn) const
    {
        switch (links)
        {
        case 1: return fn(view<1, vertBoned1W>());
        case 2: return fn(view<2, vertBoned2W>());
        case 3: return fn(view<3, vertBoned3W>());
        default: VERIFY(links == 4); return fn(view<4, vertBoned4W>());
        }
    }

    template <class Skeleton>
    void collect(Skeleton* skeleton, u16 child, u32 base, const u16* indices, u32 count) const
    {
        visit([&](auto v)
        {
            for (u32 i = 0; i < count; ++i)
                for (auto bone : v.points[base + indices[i]].bones)
                    skeleton->LL_GetData(u16(bone)).AppendFace(child, u16(i / 3));
        });
    }

    // The optional private archive has already packed the vertices. Rebuild
    // BonesUsed in the same order as CSkeletonX, including single-bone meshes.
    bool load_stored(u32 type, u8* src, u32 count, u32 chunk_bytes, xr_vector<u16>& bones)
    {
        const u32 n = type - media::first_vertex_type;
        if (n < 1 || n > 4) return false;
        R_ASSERT2(no_device(), "Simulation models require NullRenderer");
        R_ASSERT2(!xrr_server_has_flag("-s3_verify_vertices") && !xrr_server_has_flag("-s3_full_vertices"),
                  "Vertex comparison requires the original models");
        R_ASSERT2(count && 8 + u64(count) * media::vertex_size[n] == chunk_bytes, "Invalid stored geometry");
        const u32 bytes = chunk_bytes - 8;
        storage.create(ContentProfile::geometry(src, bytes, n, count), bytes, src);
        links = u8(n);
        visit([&](auto v)
        {
            for (u32 i = 0; i < count; ++i)
                for (auto id : v.points[i].bones)
                {
                    const u16 bone = u16(id);
                    if (std::find(bones.begin(), bones.end(), bone) == bones.end()) bones.push_back(bone);
                }
        });
        if (xrr_server_has_flag("-s3_profile"))
        {
            stored.fetch_add(count, std::memory_order_relaxed);
            input.fetch_add(bytes, std::memory_order_relaxed);
            output.fetch_add(bytes, std::memory_order_relaxed);
        }
        return true;
    }

    static void report()
    {
        Msg("[s3headless] skin input_bytes=%llu collision_bytes=%llu verified_vertices=%llu stored_vertices=%llu",
            input.load(), output.load(), verified.load(), stored.load());
    }
};
}
