#include "stdafx.h"
#include "pch_script.h"
#include "xrr_server_hooks.h"
#include "ai_space.h"
#include "script_engine.h"

// What a player's work changed for the squad. Squadmates on this map have it
// already. The others get it on their own map, see s3_news_host.script.
void xrr_squad_tell_goodwill(pcstr community, s32 value, bool is_delta)
{
    if (!xrr_server_ingame() || !xrr_squad_scope()) return;
    luabind::functor<void> tell;
    R_ASSERT(ai().script_engine().functor("s3_news_host.goodwill", tell));
    tell(community, value, is_delta);
}

void xrr_squad_tell_info(pcstr info, bool known)
{
    luabind::functor<void> tell;
    R_ASSERT(ai().script_engine().functor("s3_news_host.info", tell));
    tell(info, known);
}
