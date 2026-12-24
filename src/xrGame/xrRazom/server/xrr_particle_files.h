#pragma once

#include "xrr_headless.h"
#include <atomic>

namespace xrr_simulation
{
// The runtime reads the compiled action stream. Only the particle editor
// needs the source properties and their maps after compilation.
inline std::atomic<size_t> discarded_actions{0};
inline std::atomic<size_t> retired_children{0};

inline bool retire_pending_children(size_t count)
{
    if (!no_device()) return false;
    if (xrr_server_has_flag("-s3_profile"))
        retired_children.fetch_add(count, std::memory_order_relaxed);
    return true;
}

template <class Actions>
void drop_editor_actions(Actions& actions)
{
    if (!no_device()) return;
    if (xrr_server_has_flag("-s3_profile"))
        discarded_actions.fetch_add(actions.size(), std::memory_order_relaxed);
    for (auto*& action : actions) xr_delete(action);
    actions.clear_and_free();
}

inline bool particle_editor_available()
{
    if (!no_device()) return true;
    Msg("Particle import and export need a full drawing client");
    return false;
}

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
            Msg("[s3headless] particle files opened=%zu indexed=%zu editor_actions_released=%zu retired_children=%zu",
                opened, opened + pending.size(), discarded_actions.load(std::memory_order_relaxed),
                retired_children.load(std::memory_order_relaxed));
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
};
}
