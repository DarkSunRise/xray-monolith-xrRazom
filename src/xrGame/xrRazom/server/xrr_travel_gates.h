#pragma once
#include "../player/xrr_peer_data.h"
#include <unordered_map>

class XrrPeerDb;
class XrrPlayerManager;

bool xrr_travel_valid_name(pcstr nickname);
bool xrr_server_can_admit_character(const XrrPeerDb& db, pcstr nickname, const XrrPlayerManager& players);

// Which characters may enter this world. Commands come from the coordinator,
// which owns the decision. A saved profile never grants access by itself.
class XrrTravelGates
{
public:
    bool command(pcstr op, pcstr nickname, u64 netid, XrrPeerDb& db, const XrrPlayerManager& players, int capacity);
    bool admit(const XrrPeerDb& db, pcstr nickname, u64 netid);
    // Without a coordinator's crossing: its own character, or a new one.
    bool open(XrrPeerDb& db, pcstr nickname, u64 netid);
    bool waiting(pcstr nickname, u64 netid) const;
    void clear() { m_gates.clear(); }

private:
    struct Gate
    {
        xr_string nickname;
        u64 netid;
        bool open;
        // Only a destination explicitly expecting this peer can hold its HELLO.
        // A frozen source stays closed, with no pending connection.
        u32 wait_until = 0;
    };
    u32  waiting_count() const;
    bool identity_taken(const XrrPeerDb& db, const xr_string& key, u64 netid) const;
    std::unordered_map<xr_string, Gate> m_gates;  // XrrPeerDb::to_lower(nickname)
};

XrrTravelGates& xrr_travel_gates();
