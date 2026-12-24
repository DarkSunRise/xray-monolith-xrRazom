#ifndef SoundRender_SourceH
#define SoundRender_SourceH
#pragma once

#include "SoundRender_Cache.h"
#include "../xrGame/xrRazom/server/xrr_delayed_sounds.h"

// refs
struct OggVorbis_File;

class XRSOUND_EDITOR_API CSoundRender_Source : public CSound_source
{
public:
	shared_str pname;
	shared_str fname;
	cache_cat CAT;

	float fTimeTotal;
	u32 dwBytesTotal;

	WAVEFORMATEX m_wformat;

	float m_fBaseVolume;
	float m_fMinDist;
	float m_fMaxDist;
	float m_fMaxAIDist;
	u32 m_uGameType;
	xrr_simulation::DelayedSound metadata;
private:
	void i_decompress_fr(OggVorbis_File* ovf, char* dest, u32 size);
	bool LoadWave(bool prefetch);
	void ensure_info() const
	{
		metadata.ensure([this] { const_cast<CSoundRender_Source*>(this)->LoadWave(false); });
	}
public:
	CSoundRender_Source();
	~CSoundRender_Source();

	bool load(LPCSTR name, bool prefetch = false);
	void unload();
	void decompress(u32 line, OggVorbis_File* ovf);

	virtual float length_sec() const { ensure_info(); return fTimeTotal; }
	virtual u32 game_type() const { ensure_info(); return m_uGameType; }
	virtual LPCSTR file_name() const { return *fname; }
	virtual float base_volume() const { ensure_info(); return m_fBaseVolume; }
	virtual u16 channels_num() const { ensure_info(); return m_wformat.nChannels; }
	virtual u32 bytes_total() const { ensure_info(); return dwBytesTotal; }
};
#endif
