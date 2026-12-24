#pragma once

#include <luabind/wrapper_base.hpp>

namespace xrr_checkpoint
{
// Only the object registry pass opts in. A mod may replace a class method
// at any time, so inspect the actual Lua dispatch on every call.
inline thread_local bool serializing = false;
bool selects_default(const luabind::wrap_base& self, const char* method);
}

// Keep the normal luabind overrides and their static fallback entry points.
// When dispatch has selected that very fallback, call it without wrapping
// the packet in a Lua userdata and making a round trip through the VM.
#define XRR_CHECKPOINT_STATE_WRITE() \
    void STATE_Write(NET_Packet& packet) override \
    { \
        try { \
            if (xrr_checkpoint::serializing && xrr_checkpoint::selects_default(*this, "STATE_Write")) \
                return STATE_Write_static(this, &packet); \
            call<void>("STATE_Write", &packet); \
        } catch (...) {} \
    } \
    static void STATE_Write_static(inherited* self, NET_Packet* packet) \
    { self->self_type::inherited::STATE_Write(*packet); }

#define XRR_CHECKPOINT_CAN_SAVE() \
    bool can_save() const override \
    { \
        try { \
            if (xrr_checkpoint::serializing && xrr_checkpoint::selects_default(*this, "can_save")) \
                return can_save_static(this); \
            return call_member<bool>(this, "can_save"); \
        } \
        CAST_FAILED(can_save, bool) \
        catch (...) { return false; } \
    } \
    static bool can_save_static(const inherited* self) \
    { return self->self_type::inherited::can_save(); }
