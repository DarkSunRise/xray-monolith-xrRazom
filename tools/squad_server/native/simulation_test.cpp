// Load the engine's collision tree, XML parser, Lua bindings and ODE memory hooks.
#include "stdafx.h"
#include "xrCDB/xrCDB.h"
#include "xrXMLParser/xrXMLParser.h"
#include <lua.hpp>
#include <luabind/luabind.hpp>
#include <ode/ode.h>
#include <cmath>

extern BOOL DllMainXrPhysics(HANDLE, DWORD, LPVOID);
enum Console_mark : int;
bool is_console_mark(Console_mark) { return false; }
void printLuaStack() {}
u32 build_id = 1;
LPCSTR build_date = __DATE__;
LPCSTR get_modded_exes_name() { return "simulation_test"; }
xr_string get_modded_exes_version_string() { return "test"; }
bool XMLLuaCallback(CXml&, LPCSTR) { return false; }

namespace
{
#define CHECK(expression) do { if (!(expression)) { \
    fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #expression); \
    std::abort(); } } while (false)

float ground_hit(float x)
{
    CDB::MODEL mesh;
    Fvector corners[4];
    corners[0].set(-1, 0, -1);
    corners[1].set(-1, 0, 1);
    corners[2].set(1, 0, 1);
    corners[3].set(1, 0, -1);
    CDB::TRI triangles[2]{};
    triangles[0].verts[1] = 1;
    triangles[0].verts[2] = 2;
    triangles[1].verts[1] = 2;
    triangles[1].verts[2] = 3;
    mesh.build(corners, 4, triangles, 2);
    CDB::COLLIDER query;
    Fvector origin, direction;
    query.ray_query(&mesh, origin.set(x, 7, .125f), direction.set(0, -1, 0), 10);
    if (!query.r_count()) return -1;
    CHECK(query.r_count() == 1);
    return query.r_begin()->range;
}

void simulation()
{
    static_assert(sizeof(CDB::TRI) == 16);
    CHECK(ground_hit(.25f) == 7 && ground_hit(2) == -1);
    CXml xml;
    xml.LoadFromString("<world><height>7</height></world>");
    CHECK(xml.ReadInt("height", 0, 0) == 7);
    luabind::allocator = [](void*, const void* p, size_t n) -> void* {
        return realloc(const_cast<void*>(p), n);
    };
    lua_State* state = luaL_newstate();
    CHECK(state);
    luaL_openlibs(state);
    luabind::open(state);
    luabind::module(state)[luabind::def("ground_hit", &ground_hit)];
    const char* source = "assert(ground_hit(-0.25) == 7 and ground_hit(2) == -1)";
    if (luaL_dostring(state, source))
    {
        fprintf(stderr, "%s\n", lua_tostring(state, -1));
        std::abort();
    }
    lua_close(state);
    auto world = dWorldCreate();
    CHECK(world);
    dWorldSetGravity(world, 0, -10, 0);
    auto body = dBodyCreate(world);
    dBodySetPosition(body, 0, 7, 0);
    dWorldQuickStep(world, .1f);
    CHECK(std::fabs(dBodyGetPosition(body)[1] - 6.9f) < .0001f);
    dWorldDestroy(world);
}
}

int main()
{
    Debug._initialize(true);
    CHECK(DllMainXrPhysics(nullptr, DLL_PROCESS_ATTACH, nullptr));
    Core._initialize("simulation_test", nullptr, FALSE);
    simulation();
    Core._destroy();
    CHECK(DllMainXrPhysics(nullptr, DLL_PROCESS_DETACH, nullptr));
    Debug._destroy();
    puts("PASS native XML, LuaJIT -> luabind -> xrCDB ray and ODE with xrPhysics allocator");
}
