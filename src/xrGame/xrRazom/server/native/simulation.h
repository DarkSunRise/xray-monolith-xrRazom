#pragma once

// Linux runs both -s3_server and -s3_headless through the same X-Ray game
// lifecycle. Rendering and window messages have no role in the simulation.
struct lua_State;
namespace xrr_simulation
{
void install_lua_files(lua_State* state);
void install_renderer();
void remove_renderer();
void request_exit();
bool running();
}
