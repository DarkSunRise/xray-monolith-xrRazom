#pragma once

#include "xrr_headless.h"
#include "xrr_stored_media.h"
#include <vorbis/vorbisfile.h>
#include <limits>

namespace xrr_simulation
{
// Present the original inputs to LoadWave. It remains the only interpreter
// of distance, volume and game type, including older comment versions.
class WaveInfo
{
    IReader* reader;
    OggVorbis_File file{};
    bool opened = false;
    media::Wave stored{};
    vorbis_info layout{};

    bool read_stored()
    {
        if (!no_device() || reader->length() != sizeof(stored)) return false;
        memcpy(&stored, reader->pointer(), sizeof(stored));
        if (stored.tag != media::wave_type) return false;
        u32 version = 0;
        memcpy(&version, stored.comment, 4);
        R_ASSERT2((stored.channels == 1 || stored.channels == 2) && stored.samples > 0 &&
                  stored.samples <= (std::numeric_limits<s64>::max)() / 4 &&
                  (!stored.comment_bytes || stored.comment_bytes == media::Wave::used_bytes(version)),
                  "Invalid stored sound information");
        layout.rate = 44100;
        layout.channels = int(stored.channels);
        static const bool logged = []
        {
            if (xrr_server_has_flag("-s3_profile")) Msg("[s3headless] stored sound information");
            return true;
        }();
        (void)logged;
        return true;
    }

public:
    vorbis_info* info = nullptr;

    WaveInfo(IReader* wave, ov_callbacks callbacks) : reader(wave)
    {
        if (read_stored()) info = &layout;
        else if (ov_open_callbacks(reader, &file, nullptr, 0, callbacks) == 0)
        {
            opened = true;
            info = ov_info(&file, -1);
        }
    }

    WaveInfo(const WaveInfo&) = delete;
    WaveInfo& operator=(const WaveInfo&) = delete;

    ~WaveInfo()
    {
        if (opened) ov_clear(&file);
        FS.r_close(reader);
    }

    s64 samples() { return opened ? ov_pcm_total(&file, -1) : stored.samples; }

    void* comment(u32& size)
    {
        if (!opened)
        {
            size = stored.comment_bytes;
            return size ? stored.comment : nullptr;
        }
        auto* text = ov_comment(&file, -1);
        if (!text || !text->comments) return nullptr;
        size = text->comment_lengths[0];
        return text->user_comments[0];
    }
};
}
