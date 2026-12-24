#pragma once

#include "xrr_content_profile.h"

namespace xrr_simulation
{
// The PM renderer can select a different slide window for each distance.
// CollectBoneFaces, PickBone and EnumBoneVertices all use the first one.
inline bool collision_lod_only()
{
    static const bool enabled = no_device() && !xrr_server_has_flag("-s3_full_lods");
    return enabled;
}

inline u32 lod_count(u32 total)
{
    return total && collision_lod_only() ? 1u : total;
}

inline bool load_hit_faces(IReader& model, FSlideWindowItem& windows, IRender_Mesh& mesh, ref_smem<u16>& indices)
{
    if (!collision_lod_only() || !windows.count) return false;
    FSlideWindow& full = windows.sw[0];
    if (!full.num_tris) return false;

    const u32 bytes = model.find_chunk(OGF_INDICES);
    R_ASSERT2(bytes >= sizeof(u32), "Missing progressive skeleton indices");
    const u32 total = model.r_u32();
    const u32 count = u32(full.num_tris) * 3;
    R_ASSERT2(4 + u64(total) * sizeof(u16) <= bytes && u64(full.offset) + count <= total,
        "Invalid collision window in progressive skeleton");
    const auto src = static_cast<u16*>(model.pointer());
    const auto first = src + full.offset;
    const u32 kept = count * sizeof(u16);
    indices.create(crc32(first, kept), count, first);
    if (xrr_server_has_flag("-s3_verify_lods"))
    {
        ref_smem<u16> reference;
        reference.create(crc32(src, total * sizeof(u16)), total, src);
        R_ASSERT2(!memcmp(*indices, *reference + full.offset, kept), "Progressive skeleton faces changed");
        ContentProfile::checked_faces.fetch_add(full.num_tris, std::memory_order_relaxed);
    }
    ContentProfile::all_indices.fetch_add(total, std::memory_order_relaxed);
    ContentProfile::used_indices.fetch_add(count, std::memory_order_relaxed);
    // The face IDs stored on bones are relative to the selected window.
    // Rebase that window after copying, leaving the mapped OGF untouched.
    full.offset = 0;
    mesh.iCount = count;
    mesh.dwPrimitives = full.num_tris;
    return true;
}
}
