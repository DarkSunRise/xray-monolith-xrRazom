#pragma once

#include "xrr_server_hooks.h"
#include <map>
#include <set>
#include <string>

// Around a change of squads: what each connected player sees of all that is not
// simply the world's. The difference is sent afterwards.
struct XrrSquadSeen
{
    std::map<u64, std::set<std::string>> infos, spots;
};
XrrSquadSeen xrr_squad_seen(XrrHost& host);
void xrr_squad_send_changes(XrrHost& host, const XrrSquadSeen& before);

// A player's own part of the progress moves between maps in the character's record.
void xrr_squad_leave(XrrHost& host, u64 netid);

// What the squad learned on another map, or finished with, while this player was not there.
void xrr_squad_hear_info(XrrHost& host, u64 netid, pcstr info, bool known);
// The marks that an object has on the map now: a squad learns of them, or one player is done with them.
void xrr_squad_know_spots(XrrHost& host, u64 netid, u32 id, bool known);

// For the world's save.
std::string xrr_squad_save_progress();
void xrr_squad_load_progress(pcstr text);

// xrr_squads.cpp: the player and the squadmates, also those on other maps.
xr_vector<u64> xrr_squad_members(u64 netid);
