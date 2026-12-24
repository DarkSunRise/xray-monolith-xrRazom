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
// The validity check in this ODE fork rejects all six exceptional classes.
enum { _FPCLASS_SNAN=1, _FPCLASS_QNAN=2, _FPCLASS_NINF=4, _FPCLASS_PINF=8, _FPCLASS_ND=16, _FPCLASS_PD=32 };
inline int _fpclass(double x)
{
    switch (std::fpclassify(x)) {
    case FP_NAN: return _FPCLASS_QNAN;
    case FP_INFINITE: return std::signbit(x) ? _FPCLASS_NINF : _FPCLASS_PINF;
    case FP_SUBNORMAL: return std::signbit(x) ? _FPCLASS_ND : _FPCLASS_PD;
    default: return 0;
    }
}
#endif
