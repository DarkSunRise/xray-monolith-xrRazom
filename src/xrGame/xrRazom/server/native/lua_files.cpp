#include "xrCore/xrCore.h"
#include <lua.hpp>

// Mod APIs and the save format expose backslashes. Translate paths only at
// Lua's disk boundary, just as xrCore does for native reads and writes.
namespace
{
int call_file_api(lua_State* state)
{
    if (lua_type(state, 1) == LUA_TSTRING)
    {
        const auto* filename = lua_tostring(state, 1);
        if (*filename)
        {
            const auto path = xr::posix::path(filename);
            lua_pushlstring(state, path.data(), path.size());
            lua_replace(state, 1);
        }
    }
    const int args = lua_gettop(state);
    lua_pushvalue(state, lua_upvalueindex(1));
    lua_insert(state, 1);
    lua_call(state, args, LUA_MULTRET);
    return lua_gettop(state);
}

void wrap(lua_State* state, const char* table, std::initializer_list<const char*> names)
{
    lua_getglobal(state, table);
    for (const char* name : names)
    {
        lua_getfield(state, -1, name);
        if (lua_isfunction(state, -1))
        {
            lua_pushcclosure(state, call_file_api, 1);
            lua_setfield(state, -2, name);
        }
        else lua_pop(state, 1);
    }
    lua_pop(state, 1);
}
}

namespace xrr_simulation
{
void install_lua_files(lua_State* state)
{
    wrap(state, "io", {"open", "lines", "input", "output"});
    wrap(state, "_G", {"loadfile", "dofile"});
    wrap(state, "lfs", {"attributes", "symlinkattributes", "dir", "chdir", "mkdir", "rmdir", "touch", "lock_dir"});

    string_path filename;
    FS.update_path(filename, "$game_scripts$", "?.lua");
    const auto pattern = xr::posix::path(filename);
    lua_getglobal(state, "package");
    lua_getfield(state, -1, "path");
    lua_pushfstring(state, "%s;%s", lua_tostring(state, -1), pattern.c_str());
    lua_setfield(state, -3, "path");
    lua_pop(state, 2);
}
}
