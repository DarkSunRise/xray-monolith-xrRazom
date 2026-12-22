#pragma once

// For XrrSquad() in xrr_squads.cpp.
void xrr_squad_set_scope(u64 netid, u16 journal);
void xrr_squad_move_task(const shared_str& id, u16 from, u16 to);
