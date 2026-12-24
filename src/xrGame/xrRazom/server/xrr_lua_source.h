#pragma once

#include <chrono>
#include <regex>
#include <string>
#include <unordered_map>
#include "../core/xrr_server_mode.h"

// Both unlocalizer expressions are anchored to "local" followed by whitespace.
// Test that necessary condition before doing any regex work.
namespace xrr_lua_source
{
inline bool candidate(const xr_string& line)
{
    return line.size() > 5 && line.compare(0, 5, "local") == 0 &&
        (line[5] == ' ' || line[5] == '\t');
}

inline const std::regex& function_pattern()
{
    static const std::regex pattern(R"((^local)([\t ]+)(function)([\t ]+)([_a-zA-Z].*)([\t ]*)(\(.*$))");
    return pattern;
}

inline const std::regex& variable_pattern()
{
    static const std::regex pattern(R"((^local)([\t ]+)(.*))");
    return pattern;
}

inline const std::regex& comment_pattern()
{
    static const std::regex pattern(R"((.*)--.*)");
    return pattern;
}

// One sample per transformed file, independent of nested Lua imports.
class Sample
{
    using Clock = std::chrono::steady_clock;
    const char* name;
    Clock::time_point start;
public:
    explicit Sample(const char* ns) : name(ns), start(Clock::now()) {}
    ~Sample()
    {
        static const bool profile = xrr_server_has_flag("-s3_profile");
        if (profile)
            Msg("[s3load] unlocal_us=%lld script=%s",
                std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - start).count(), name);
    }
};

// Keep immutable bytecode across client map changes. Never cache a Lua value,
// a closure or the result of executing a module. Verify the final input bytes
// (including its namespace, unlocalizers and xrRazom rewrites) on every hit.
// Only this process can supply bytecode. Nothing is persisted or read from peers.
class Chunks
{
    struct Entry { std::string source, code; };
    std::unordered_map<std::string, Entry> files;
    static constexpr size_t budget = 24 * 1024 * 1024;
    size_t bytes = 0;
    unsigned hits = 0, misses = 0;
    long long hit_us = 0, miss_us = 0;
    const bool profiling = xrr_server_has_flag("-s3_profile");
    const bool cache = xrr_client_online() && !xrr_server_has_flag("-s3_no_lua_cache");

    static int write(lua_State*, const void* data, size_t size, void* context)
    {
        auto& code = *static_cast<std::string*>(context);
        if (size > budget - code.size()) return 1;
        if (size) code.append(static_cast<const char*>(data), size);
        return 0;
    }

public:
    void begin_vm()
    {
        if (profiling && hits + misses)
            Msg("[s3load] lua_hits=%u misses=%u hit_us=%lld miss_us=%lld cached_bytes=%llu",
                hits, misses, hit_us, miss_us, static_cast<unsigned long long>(bytes));
        hits = misses = 0;
        hit_us = miss_us = 0;
    }

    int load(lua_State* L, const char* source, size_t size, const char* name)
    {
        using Clock = std::chrono::steady_clock;
        if ((!cache && !profiling) || !name || name[0] != '@' || !size)
            return luaL_loadbuffer(L, source, size, name);
        const auto start = Clock::now();
        const auto elapsed = [&] { return std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - start).count(); };
        const bool eligible = cache && size >= 1024 && size < budget && source[0] != '\x1b';
        auto it = eligible ? files.find(name) : files.end();
        if (it != files.end())
        {
            const auto& one = it->second;
            if (one.source.size() == size && !memcmp(one.source.data(), source, size))
            {
                if (!luaL_loadbuffer(L, one.code.data(), one.code.size(), name))
                {
                    ++hits;
                    hit_us += elapsed();
                    return 0;
                }
                lua_pop(L, 1); // restore the caller's stack and use the original compiler
            }
            bytes -= one.source.capacity() + one.code.capacity();
            files.erase(it);
        }
        const int error = luaL_loadbuffer(L, source, size, name);
        if (!error && eligible && size < budget - bytes)
        {
            Entry one;
            if (!lua_dump(L, write, &one.code) && !one.code.empty())
            {
                one.source.assign(source, size);
                const size_t cost = one.source.capacity() + one.code.capacity();
                if (cost <= budget - bytes)
                {
                    bytes += cost;
                    files.emplace(name, std::move(one));
                }
            }
        }
        ++misses;
        miss_us += elapsed();
        return error;
    }
};

inline Chunks& chunks()
{
    static thread_local Chunks local;
    return local;
}
}
