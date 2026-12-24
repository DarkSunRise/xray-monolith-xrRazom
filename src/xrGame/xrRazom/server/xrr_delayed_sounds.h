#pragma once

#include "xrr_headless.h"
#include <mutex>

namespace xrr_simulation
{
// Register the exact source name immediately. Only the Vorbis information
// waits for first use. A game object, Lua and an emitter can share a source.
class DelayedSound
{
    bool deferred = false;
    mutable std::once_flag opened;

public:
    bool select(bool prefetch, bool level)
    {
        static const bool eager = xrr_server_has_flag("-s3_eager_sounds");
        deferred = no_device() && !eager && !prefetch && !level;
        return deferred;
    }

    template <class Read>
    void ensure(Read read) const
    {
        if (deferred) std::call_once(opened, read);
    }

    template <class Data>
    bool initialize(Data& sound, int game_type) const
    {
        if (!deferred) return false;
        sound.g_type = game_type;
        sound.dwBytesTotal = 0;
        sound.fTimeTotal = -1.f; // no duration has been requested yet
        return true;
    }

    // At playback and before concatenating tails the engine needs the
    // original fields, including the resolved AI type and byte count.
    template <class Data>
    static void resolve(Data& sound)
    {
        if (sound.fTimeTotal >= 0.f) return;
        sound.g_type = sound.get_game_type();
        sound.dwBytesTotal = sound.handle->bytes_total();
        sound.fTimeTotal = sound.handle->length_sec();
    }
};
}
