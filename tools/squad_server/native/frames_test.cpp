// Exercise the real frame registry without starting the engine or a window.
#include <cstdint>
#include <cstdlib>
#include <cstdio>
#include <vector>

using u32 = std::uint32_t;
template<class T> using xr_vector = std::vector<T>;
#define ENGINE_API
#define _BCL
#ifndef _MSC_VER
#define __fastcall
#define __cdecl
#endif
#define VERIFY(condition) do { if (!(condition)) std::abort(); } while (false)
#include "xrEngine/pure.h"

namespace
{
struct Listener
{
    CRegistrator<Listener>& registry;
    Listener* remove = nullptr;
    unsigned calls = 0;
};

void __fastcall update(void* entry)
{
    auto& current = *static_cast<Listener*>(entry);
    ++current.calls;
    if (current.remove) current.registry.Remove(current.remove);
}
}

int main()
{
    CRegistrator<Listener> registry;
    registry.Process(update);
    VERIFY(!registry.in_process);
    // CApplication disconnects the level while processing the very same frame.
    Listener level{registry}, app{registry, &level}, captured{registry};
    registry.Add(&level);
    registry.Add(&app, REG_PRIORITY_HIGH);
    registry.Process(update);
    VERIFY(app.calls == 1 && level.calls == 0 && registry.R.size() == 1);
    registry.Add(&captured, REG_PRIORITY_CAPTURE);
    registry.Add(&level);
    registry.Remove(&level);
    registry.Process(update);
    VERIFY(captured.calls == 1 && app.calls == 1 && level.calls == 0);
    registry.Remove(&captured);
    registry.Remove(&app);
    VERIFY(registry.R.empty());
    std::puts("PASS frame listener removed during dispatch, capture and teardown");
}
