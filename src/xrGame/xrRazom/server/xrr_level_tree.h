#pragma once

#include "xrr_headless.h"
#include <chrono>

namespace Opcode
{
// CObjectSpace always uses an unquantized, complete no-leaf OPCODE tree.
// Emit that layout directly. Keep the engine's triangle IDs, split rules
// and child order. All queries still use OPCODE's own traversal functions.
struct XrrLevelTree
{
    using Node = AABBNoLeafNode;
    using Clock = std::chrono::steady_clock;
    const CDB::TRI* faces;
    const Fvector* vertices;

    Point vertex(u32 index) const
    {
        const auto& p = vertices[index];
        return Point(p.x, p.y, p.z);
    }

    uintptr_t emit(Node* out, Node* input, u32 count, u32 depth) const
    {
        if (count == 1) return (input->mData << 1) | 1;
        if (depth > 128) return 0;

        Point low(flt_max, flt_max, flt_max), high(flt_min, flt_min, flt_min);
        Point mean(0, 0, 0);
        for (u32 i = 0; i < count; ++i)
        {
            const auto& tri = faces[input[i].mData];
            const Point a = vertex(tri.verts[0]), b = vertex(tri.verts[1]), c = vertex(tri.verts[2]);
            low.Min(a).Min(b).Min(c);
            high.Max(a).Max(b).Max(c);
            const auto& center = input[i].mAABB.mCenter;
            mean.x += center.x;
            mean.y += center.y;
            mean.z += center.z;
        }
        mean /= float(count);

        // OPC_AABBTree.cpp chooses the axis by sample variance. The split
        // calls GetSplittingValueEx (box midpoint), not the separate triangle
        // builder overload named GetSplittingValue. Ties go to the negative side.
        Point variance(0, 0, 0);
        for (u32 i = 0; i < count; ++i)
        {
            const auto& center = input[i].mAABB.mCenter;
            const float dx = center.x - mean.x, dy = center.y - mean.y, dz = center.z - mean.z;
            variance.x += dx * dx;
            variance.y += dy * dy;
            variance.z += dz * dz;
        }
        variance /= float(count - 1);
        const auto axis = variance.LargestAxis();
        AABB box;
        box.SetMinMax(low, high);
        const float split = box.GetCenter(axis);
        u32 positive = 0;
        for (u32 i = 0; i < count; ++i)
        {
            if (input[i].mAABB.mCenter[axis] > split)
            {
                if (positive != i)
                {
                    std::swap(input[positive].mAABB.mCenter, input[i].mAABB.mCenter);
                    std::swap(input[positive].mData, input[i].mData);
                }
                ++positive;
            }
        }
        if (!positive || positive == count) positive = count / 2;

        // A subtree over k faces always uses k-1 nodes. Its two output
        // ranges are [1, positive) and [positive, count-1). Output starts
        // at or after input. Finish the right range before the left can
        // overwrite its scratch space. Publish the parent last.
        const auto right = emit(out + positive, input + positive, count - positive, depth + 1);
        if (!right) return 0;
        const auto left = emit(out + 1, input, positive, depth + 1);
        if (!left) return 0;
        box.GetCenter(out->mAABB.mCenter);
        box.GetExtents(out->mAABB.mExtents);
        out->mData = left;
        out->mData2 = right;
        return reinterpret_cast<uintptr_t>(out);
    }

    OPCODE_Model* create(u32 count, u32 vertex_count) const
    {
        auto* output = CNEW(AABBNoLeafTree)();
        output->mNbNodes = count - 1;
        // The extra slot lets the output array double as the scratch array.
        // Before splitting, each entry stores one triangle ID and centroid.
        Node* nodes = output->mNodes = CALLOC(Node, count);
        R_ASSERT(nodes);
        u32 degenerate = 0;
        for (u32 i = 0; i < count; ++i)
        {
            const auto* ids = faces[i].verts;
            R_ASSERT2(ids[0] < vertex_count && ids[1] < vertex_count && ids[2] < vertex_count,
                "Invalid triangle in level collision model");
            degenerate += ids[0] == ids[1] || ids[0] == ids[2] || ids[1] == ids[2];
            const Point a = vertex(ids[0]), b = vertex(ids[1]), c = vertex(ids[2]);
            new (nodes + i) Node();
            nodes[i].mAABB.mCenter = (a + b + c) * INV3;
            nodes[i].mData = i;
        }
        if (degenerate)
            Msg("OPCODE WARNING: found %u degenerate faces in model! Collision might report wrong results!", degenerate);
        if (!emit(nodes, nodes, count, 0))
        {
            CDELETE(output);
            return nullptr;
        }
        auto* model = CNEW(OPCODE_Model)();
        model->mNoLeaf = true;
        model->mQuantized = false;
        model->mTree = output;
        return model;
    }

    static void match(const CDB::MODEL& level, const OPCODE_Model& candidate)
    {
        // Verification uses the original builder over a separate copy of the
        // already remapped data. Never publish either tree midway through this check.
        CDB::MODEL original;
        original.build(level.verts, level.verts_count, level.tris, level.tris_count);
        R_ASSERT(original.status == CDB::MODEL::S_READY);
        const auto* expected = static_cast<const AABBNoLeafTree*>(original.tree->GetTree());
        const auto* result = static_cast<const AABBNoLeafTree*>(candidate.GetTree());
        R_ASSERT(result->GetNbNodes() == expected->GetNbNodes());
        const auto* a = expected->GetNodes();
        const auto* b = result->GetNodes();
        const auto corresponding = [a, b](uintptr_t reference, uintptr_t actual)
        {
            if (reference & 1) return reference == actual;
            return actual - uintptr_t(b) == reference - uintptr_t(a);
        };
        for (u32 i = 0; i < result->GetNbNodes(); ++i)
        {
            R_ASSERT2(!memcmp(&a[i].mAABB, &b[i].mAABB, sizeof(a[i].mAABB)),
                "Level collision tree bounds differ from OPCODE");
            R_ASSERT2(corresponding(a[i].mData, b[i].mData) && corresponding(a[i].mData2, b[i].mData2),
                "Level collision tree topology differs from OPCODE");
        }
    }

    static void build(CDB::MODEL& level)
    {
        if (!xrr_simulation::no_device())
        {
            level.build_tree();
            return;
        }
        const bool verify = xrr_server_has_flag("-s3_verify_cform");
        const bool stock = xrr_server_has_flag("-s3_stock_cform");
        const bool profile = verify || xrr_server_has_flag("-s3_profile");
        const auto began = Clock::now();
        const u32 count = level.tris_count;
        const XrrLevelTree builder{level.tris, level.verts};
        auto* tree = !stock && count >= 2 ? builder.create(count, level.verts_count) : nullptr;
        if (!tree)
        {
            R_ASSERT2(!verify, "Cannot verify the direct level collision tree");
            level.build_tree();
        }
        const auto elapsed = std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - began).count();
        if (verify) match(level, *tree);
        if (profile)
            Msg("[s3headless] cform faces=%u nodes=%u direct=%d build_us=%lld verified=%u",
                count, count - 1, int(tree != nullptr), elapsed, verify ? count - 1 : 0u);
        if (tree)
        {
            level.tree = tree;
            level.status = CDB::MODEL::S_READY;
        }
    }
};
}
