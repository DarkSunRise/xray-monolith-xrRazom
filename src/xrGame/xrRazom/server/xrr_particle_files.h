#pragma once

#include "xrr_headless.h"

namespace xrr_simulation
{
// The list of names, binary fallback and override order stay in CPSLibrary.
// Only the loose INI bodies wait until first use. Effects that are actually
// played use their real actions, durations, children and collision callbacks.
class ParticleFiles
{
    xrCriticalSection mutex;
    xr_unordered_map<const void*, shared_str> pending;
    size_t opened = 0;

    template <class Definition>
    static BOOL read(Definition* definition, LPCSTR path)
    {
        CInifile ini(path, TRUE, TRUE, FALSE);
        return definition->Load2(ini);
    }

public:
    static ParticleFiles* create()
    {
        return no_device() && !xrr_server_has_flag("-s3_eager_particles") ? xr_new<ParticleFiles>() : nullptr;
    }

    ~ParticleFiles()
    {
        if (xrr_server_has_flag("-s3_profile"))
            Msg("[s3headless] particle files opened=%zu indexed=%zu", opened, opened + pending.size());
    }

    template <class Definition>
    static BOOL add(ParticleFiles* files, Definition* definition, LPCSTR path)
    {
        if (!files) return read(definition, path);
        files->pending.emplace(definition, path);
        return TRUE;
    }

    template <class Definition>
    Definition* resolve(Definition* definition)
    {
        // A group can request a child while the main thread starts an effect.
        // Publish the original object only after its full initialization.
        xrCriticalSectionGuard guard(&mutex);
        auto entry = pending.find(definition);
        if (entry == pending.end()) return definition;
        if (!read(definition, entry->second.c_str())) return nullptr;
        pending.erase(entry);
        ++opened;
        return definition;
    }

    template <class Effects, class Groups>
    void resolve_all(Effects& effects, Groups& groups)
    {
        for (auto* definition : effects) resolve(definition);
        for (auto* definition : groups) resolve(definition);
    }
};
}
