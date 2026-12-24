// Optional, single-threaded archive tool. Compile the project's LZHUF codec
// with CRT memory management. Do not initialize the game or ship this DLL.
#include <cstdint>
#include <cstdlib>
#include <cstdio>
#include <cstring>
#include <io.h>
#include <fcntl.h>
#include <sys/stat.h>

#include "../../src/xrCore/rt_lzo1x.h"

extern "C" __declspec(dllexport) uint32_t s3_unpack(
    const uint8_t* src, uint32_t bytes, uint8_t* out, uint32_t capacity)
{
    lzo_uint length = capacity;
    const int status = lzo1x_decompress_safe(src, bytes, out, &length, nullptr);
    return status == LZO_E_OK && length == capacity ? capacity : 0;
}

// LzHuf.cpp normally includes xrCore's precompiled header (guard stdafxH).
// Only this tool translation unit supplies the primitive types and allocator.
#ifndef stdafxH
#error Compile this tool and rt_lzo1x_d2.cpp with /DstdafxH outside xrCore.
#endif
#define IC inline
using u8 = unsigned char;
using u32 = uint32_t;
#define xr_malloc malloc
#define xr_realloc realloc
#define xr_free free
#include "../../src/xrCore/LzHuf.cpp"

extern "C" __declspec(dllexport) uint32_t s3_index(uint8_t* src, uint32_t bytes, uint8_t* out, uint32_t capacity)
{
    if (bytes < 4 || bytes > 32*1024*1024) return 0;
    uint32_t size;
    memcpy(&size, src, 4);
    if (!size || size > capacity || size > 32*1024*1024) return 0;
    uint8_t* data = nullptr;
    unsigned length = 0;
    _decompressLZ(&data, &length, src, bytes);
    if (size == length) memcpy(out, data, size);
    fs.OutRelease();
    return size == length ? size : 0;
}
