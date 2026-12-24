// A synthetic function from the Windows test interpreter (LuaJIT 2.0.4,
// x86-64). A distro LuaJIT may expose the same API but reject the bytecode
// embedded in a GAMMA .scoc. No profile, script mod or game save is needed.
#include <lua.hpp>
#include <cstdio>

extern int luaopen_lua_extensions(lua_State*, bool);

int main()
{
    auto* state = luaL_newstate();
    if (!state) return 1;
    luaL_openlibs(state);
    luaopen_lua_extensions(state, false);
    const int status = luaL_dostring(state, R"lua(
        local hex = "1b4c4a01000c4073332d736176652e6c756123000203000001030c0100160200001e020102480202000600000061000004620000040000"
        local win = hex:gsub("..", function(pair) return string.char(tonumber(pair, 16)) end)
        local fn = assert(loadstring(win))
        assert(fn(7, 4) == 25)
        local compiled = assert(loadstring("return function(a,b) return a*3+b end", "@s3-save.lua"))()
        assert(string.dump(compiled) == win, "saved bytecode differs from Windows")

        local value = 7
        local object = {fn = fn, add = function(n) return n + value end}
        local data = {object, object}
        data.self = data
        local stored = marshal.encode(data)
        local restored = marshal.decode(stored)
        assert(restored[1] == restored[2] and restored.self == restored)
        assert(restored[1].fn(7, 4) == 25 and restored[1].add(8) == 15)
    )lua");
    if (status) std::fprintf(stderr, "%s\n", lua_tostring(state, -1));
    lua_close(state);
    return status ? 1 : 0;
}
