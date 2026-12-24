#pragma once
#include "../xrCore_platform.h"
#include <cstdio>
#ifdef _WIN32
#include <io.h>
#endif

namespace xr::io
{
#ifdef __linux__
using posix::open_file;
using posix::open_stream;
using posix::rename_file;
using posix::unlink_file;
using posix::unmap;
#else
inline int open_file(const char* name, int flags, int mode = 0) { return _open(name, flags, mode); }
inline FILE* open_stream(const char* name, const char* mode) { return std::fopen(name, mode); }
inline int rename_file(const char* from, const char* to) { return std::rename(from, to); }
inline int unlink_file(const char* name) { return _unlink(name); }
inline bool unmap(void* ptr, size_t) { return !!UnmapViewOfFile(ptr); }
#endif
}
