#pragma once

// Emotes: gestures picked from the wheel (xrr_emotes.script). One plays through the local
// phased gesture and shows the player in third person for as long as that gesture runs.

// base: a phased clip family or a single clip. sound may be empty. low: the body ends up
// near the ground, so the view orbits a lower point.
void xrr_emote_start(pcstr base, pcstr sound, bool low);

// Glides back to first person once the gesture is over, whatever ended it.
void xrr_emote_frame();

// Cuts to first person. Call before the local gesture state is dropped.
void xrr_emote_reset();
