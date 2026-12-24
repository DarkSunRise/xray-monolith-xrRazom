// stdafx.h : include file for standard system include files,
// or project specific include files that are used frequently, but
// are changed infrequently
//
#ifndef stdafxH
#define stdafxH
#pragma once

#include "../xrCore/xrCore.h"

// mmsystem.h
#define MMNOSOUND
#define MMNOMIDI
#define MMNOAUX
#define MMNOMIXER
#define MMNOJOY
#ifdef _WIN32
#include <mmsystem.h>

// mmreg.h
#define NOMMIDS
#define NONEWRIFF
#define NOJPEGDIB
#define NONEWIC
#define NOBITMAP
#include <mmreg.h>
#else
// The emitter clock only uses these PCM fields. This is never serialized.
struct WAVEFORMATEX
{
    u16 wFormatTag, nChannels;
    u32 nSamplesPerSec, nAvgBytesPerSec;
    u16 nBlockAlign, wBitsPerSample;
};
constexpr u16 WAVE_FORMAT_PCM = 1;
#endif

#include <vorbis/codec.h>
#include <vorbis/vorbisfile.h>

#include "../xrCDB/xrCDB.h"
#include "Sound.h"

#define ENGINE_API

#include "../xrCore/xr_resource.h"

#include "../xrCore/profiler.h"

#ifdef _EDITOR
# 	include "ETools.h"
#endif

#endif
