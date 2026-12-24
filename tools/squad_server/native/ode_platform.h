#pragma once
#ifndef _MSC_VER
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>

#ifndef _cdecl
#define _cdecl
#endif
#ifndef __cdecl
#define __cdecl
#endif
#ifndef __forceinline
#define __forceinline inline __attribute__((always_inline))
#endif
#define _copysign std::copysign
#include "../../../src/xrCore/platform/fpclass.h"
#endif
