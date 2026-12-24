#pragma once

#include <memory>

namespace xrr_simulation
{
// Each skeleton can have a different ordering of the same named bones.
// Resolve that ordering once, outside the per-bone blend loop.
struct MotionSlot
{
    shared_motions motions;
    BoneMotionsVec bone_motions;
    U16Vec file_bones;

    bool load_external(LPCSTR path, shared_str key, vecBones* bones)
    {
        std::shared_ptr<IReader> file(FS.r_open(path), [](IReader* r) { if (r) FS.r_close(r); });
        return file && motions.create(key, file.get(), bones, file);
    }

    void bind(vecBones& bones)
    {
        if (motions.indexed())
        {
            file_bones.reserve(bones.size());
            for (auto* b : bones) file_bones.push_back(motions.file_bone(b->name));
        }
        else
        {
            bone_motions.reserve(bones.size());
            for (auto* b : bones) bone_motions.push_back(motions.bone_motions(b->name));
        }
    }

    CMotion* sample(u16 clip, u16 bone)
    {
        if (!file_bones.empty()) return motions.sample(clip, file_bones.at(bone));
        return &bone_motions[bone]->at(clip);
    }

    float length(u16 clip, u16 bone)
    {
        if (!file_bones.empty()) return motions.length(clip);
        VERIFY(bone < bone_motions.size() && clip < bone_motions[bone]->size());
        return bone_motions[bone]->at(clip).GetLength();
    }
};
}
