#pragma once

#include "../core/xrr_server_mode.h"
#include "../bridge/xrr_bridge_session.h"
#include "xrr_checkpoint_dispatch.h"
#include <future>
#include <memory>

namespace xrr_checkpoint
{
template<class Registry>
void write_objects(Registry& objects, CMemoryWriter& stream)
{
    if (!xrr_server_online() || xrr_server_has_flag("-s3_stock_objects"))
        return objects.save(stream);

    const u32 offset = stream.tell();
    {
        struct Scope
        {
            bool previous = serializing;
            Scope() { serializing = true; }
            ~Scope() { serializing = previous; }
        } scope;
        objects.save(stream);
    }

    if (xrr_server_benchmark() && xrr_server_has_flag("-s3_verify_checkpoint"))
    {
        CMemoryWriter reference;
        objects.save(reference);
        R_ASSERT2(reference.tell() == stream.tell() - offset &&
            !memcmp(reference.pointer(), stream.pointer() + offset, reference.tell()),
            "Object checkpoint differs from the original serialization");
        Msg("[s3bench] object checkpoint identical bytes=%u", reference.tell());
    }
}

// The coordinator allows one outstanding save per map. Keep all access to
// live entities, PeerDb, Lua and the X-Ray filesystem on the game thread.
// The worker borrows the frozen buffer and uses rtc's thread-local LZO
// state. Members are destroyed in reverse order, joining the worker first.
struct Job
{
    CMemoryWriter source;
    std::unique_ptr<u8[]> bytes;
    std::future<u32> compressed;
};

inline std::unique_ptr<Job>& pending()
{
    static std::unique_ptr<Job> job;
    return job;
}

inline void poll(bool drain = false)
{
    if (!xrr_server_online()) return;
    auto& current = pending();
    if (!current || (!drain && current->compressed.wait_for(std::chrono::seconds(0)) != std::future_status::ready))
        return;

    auto job = std::move(current);
    const u32 size = job->compressed.get();
    // The .scop timestamp is the final signal seen by the server script.
    // A failed job must never replace it or acknowledge the checkpoint.
    R_ASSERT(size);
    constexpr auto name = "s3_world.scop";
    string_path path;
    FS.update_path(path, "$game_saves$", name);
    IWriter* writer = FS.w_open(path);
    R_ASSERT(writer);
    writer->w_u32(u32(-1));
    writer->w_u32(ALIFE_VERSION);
    writer->w_u32(job->source.tell());
    writer->w(job->bytes.get(), size);
    FS.w_close(writer);
#ifdef ENGINE_LUA_ALIFE_STORAGE_MANAGER_CALLBACKS
    ::luabind::functor<void> after;
    if (ai().script_engine().functor("alife_storage_manager.CALifeStorageManager_save", after))
        after(name);
#endif
    Msg("[s3server] checkpoint published, bytes=%u", size);
}

inline std::unique_ptr<Job> prepare(LPCSTR slot, bool update_name)
{
    if (!update_name || !xrr_server_online() || strcmp(slot, "s3_world") || xrr_server_has_flag("-s3_sync_save"))
        return {};
    return std::make_unique<Job>();
}

inline void queue(LPCSTR slot, std::unique_ptr<Job> job)
{
    R_ASSERT(!pending());
    job->compressed = std::async(std::launch::async, [p = job.get()]()
    {
        const u32 size = p->source.tell();
        const u32 capacity = rtc_csize(size);
        p->bytes.reset(new u8[capacity]);
        return rtc_compress(p->bytes.get(), capacity, p->source.pointer(), size);
    });
    // Capture the roster in this same tick, before any player can move.
    xrr_on_alife_save(slot);
    pending() = std::move(job);
}
}
