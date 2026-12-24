#include "stdafx.h"
#pragma hdrstop

#ifdef _WIN32
#include "SoundRender_CoreA.h"
#else
#include "SoundRender_Core.h"
#endif
#include "../xrGame/xrRazom/server/xrr_sound_events.h"

XRSOUND_API xr_token* snd_devices_token = NULL;
XRSOUND_API xr_string snd_device_name;

void CSound_manager_interface::_create(int stage)
{
	if (stage == 0)
	{
		SoundRender = xrr_simulation::create_sound();
		Sound = SoundRender;

		if (Core.ParamsData.test(ECoreParams::nosound))
		{
			SoundRender->bPresent = FALSE;
			return;
		}
		else
			SoundRender->bPresent = TRUE;
	}

	if (!SoundRender->bPresent) return;
	Sound->_initialize(stage);
}

void CSound_manager_interface::_destroy()
{
	Sound->_clear();
	xr_delete(SoundRender);
	Sound = 0;
}
