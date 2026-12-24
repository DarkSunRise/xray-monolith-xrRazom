#pragma once
#include <charconv>
#include <type_traits>
#include <climits>
#include <iterator>
#include <cstddef>
#include <cctype>
#include <cerrno>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <strings.h>
#include <malloc.h>

// glibc's x86-64 allocator satisfies the engine's 16-byte alignment.
// Clear any spare bytes, too. The engine zeros growth from usable_size.
static_assert(alignof(std::max_align_t) >= 16);
inline size_t _msize(void* ptr) { return malloc_usable_size(ptr); }
inline void* _aligned_malloc(size_t size, size_t alignment)
{
    void* ptr = nullptr;
    if (posix_memalign(&ptr, alignment, size)) return nullptr;
    memset(static_cast<char*>(ptr) + size, 0, _msize(ptr) - size);
    return ptr;
}
inline size_t _aligned_msize(void* ptr, size_t, size_t) { return _msize(ptr); }
inline void _aligned_free(void* ptr) { free(ptr); }
inline void* _aligned_realloc(void* ptr, size_t size, size_t alignment)
{
    if (!size) { free(ptr); return nullptr; }
    if (alignment <= alignof(std::max_align_t))
    {
        void* p = realloc(ptr, size);
        if (p) memset(static_cast<char*>(p) + size, 0, _msize(p) - size);
        return p;
    }
    void* p = _aligned_malloc(size, alignment);
    if (p && ptr)
    {
        memcpy(p, ptr, std::min(_msize(ptr), size));
        free(ptr);
    }
    return p;
}

inline char* itoa(int value, char* out, int radix)
{
    char buffer[sizeof(value) * CHAR_BIT + 2];
    if (radix < 2 || radix > 36) { *out = 0; return out; }
    auto result = radix == 10 ? std::to_chars(buffer, std::end(buffer), value)
                              : std::to_chars(buffer, std::end(buffer), unsigned(value), radix);
    *result.ptr = 0;
    return std::strcpy(out, buffer);
}
inline char* _itoa(int value, char* out, int radix) { return itoa(value, out, radix); }

using errno_t = int;
constexpr size_t _TRUNCATE = size_t(-1);
constexpr errno_t STRUNCATE = 80;
inline int stricmp(const char* a, const char* b) { return strcasecmp(a, b); }
inline int strnicmp(const char* a, const char* b, size_t n) { return strncasecmp(a, b, n); }
inline char* strlwr(char* s)
{
    for (char* p = s; *p; ++p) *p = char(std::tolower(static_cast<unsigned char>(*p)));
    return s;
}
inline char* strupr(char* s)
{
    for (char* p = s; *p; ++p) *p = char(std::toupper(static_cast<unsigned char>(*p)));
    return s;
}
inline char* _strlwr(char* s) { return strlwr(s); }
inline char* _strupr(char* s) { return strupr(s); }
inline int _strlwr_s(char* s, size_t n)
{
    if (!s || strnlen(s, n) == n) return EINVAL;
    strlwr(s);
    return 0;
}
template<size_t N> int _strlwr_s(char (&s)[N]) { return _strlwr_s(s, N); }

inline int strncpy_s(char* out, size_t size, const char* in, size_t count)
{
    if (!out || !size) return EINVAL;
    if (!in && count) { out[0] = 0; return EINVAL; }
    size_t n = count ? strnlen(in, std::min(count, size)) : 0;
    const bool trunc = n >= size;
    if (trunc && count != _TRUNCATE) { out[0] = 0; return ERANGE; }
    if (trunc) n = size - 1;
    if (n) std::memmove(out, in, n);
    out[n] = 0;
    return trunc ? STRUNCATE : 0;
}
inline int strcpy_s(char* out, size_t size, const char* in) { return strncpy_s(out, size, in, size); }
inline int strcat_s(char* out, size_t size, const char* in)
{
    if (!out || !size) return EINVAL;
    const auto offset = strnlen(out, size);
    int status = strcpy_s(out + offset, size - offset, in);
    if (status) out[0] = 0;
    return status;
}
template<size_t N> int strcpy_s(char (&out)[N], const char* in) { return strcpy_s(out, N, in); }
template<size_t N> int strcat_s(char (&out)[N], const char* in) { return strcat_s(out, N, in); }
template<size_t N> int strncpy_s(char (&out)[N], const char* in, size_t n) { return strncpy_s(out, N, in, n); }

inline int vsnprintf_s(char* out, size_t size, size_t count, const char* format, va_list args)
{
    if (!out || !size || !format) return -1;
    size_t limit = std::min(size - 1, count) + 1;
    int n = std::vsnprintf(out, limit, format, args);
    if (n < 0 || static_cast<size_t>(n) >= limit) return -1;
    return n;
}
inline int vsprintf_s(char* out, size_t size, const char* format, va_list args)
{
    return vsnprintf_s(out, size, _TRUNCATE, format, args);
}
template<size_t N> int vsprintf_s(char (&out)[N], const char* format, va_list args)
{
    return vsprintf_s(out, N, format, args);
}
template<typename... T> int sprintf_s(char* out, size_t size, const char* format, T... args)
{
    if (!out || !size) return -1;
    int n = std::snprintf(out, size, format, args...);
    return n >= 0 && static_cast<size_t>(n) < size ? n : -1;
}
template<size_t N, typename... T> int sprintf_s(char (&out)[N], const char* format, T... args)
{
    return sprintf_s(out, N, format, args...);
}
inline int strncat_s(char* out, size_t size, const char* text, size_t count)
{
    if (!out || !size) return EINVAL;
    size_t used = strnlen(out, size);
    if (used == size) { out[0] = 0; return EINVAL; }
    int result = strncpy_s(out + used, size - used, text, count);
    if (result && result != STRUNCATE) out[0] = 0;
    return result;
}
template<size_t N> int _strupr_s(char (&s)[N])
{
    if (strnlen(s, N) == N) return EINVAL;
    strupr(s);
    return 0;
}

// Legacy console commands use a whitespace-separated sequence of %s fields
// (each followed by an unsigned capacity) and a possible numeric suffix.
template<typename... T> int sscanf_s(const char* input, const char* fmt, T*... numbers)
{
    static_assert((!std::is_same_v<T, char> && ...));
    return std::sscanf(input, fmt, numbers...);
}
template<typename... T> int sscanf_s(const char* input, const char* fmt, char* dst, unsigned cap, T... rest)
{
    if (!input || !fmt || !dst || !cap) return -1;
    *dst = 0;
    fmt += std::strspn(fmt, " \t\r\n");
    if (*fmt++ != '%') return -1;
    unsigned width = 0;
    while (*fmt >= '0' && *fmt <= '9') width = width * 10 + (*fmt++ - '0');
    if (*fmt++ != 's') return -1;
    input += std::strspn(input, " \t\r\n");
    size_t len = std::strcspn(input, " \t\r\n");
    if (width && len > width) len = width;
    if (!len || len >= cap) return 0;
    std::memcpy(dst, input, len);
    dst[len] = 0;
    if constexpr (sizeof...(T))
        return 1 + std::max(0, sscanf_s(input + len, fmt, rest...));
    return 1;
}

#define _vsnprintf std::vsnprintf
#define _snprintf std::snprintf
#define _vsnprintf_s vsnprintf_s
#define _strdup strdup
#define _copysign std::copysign
#define _strtoi64 strtoll
#define _strtoui64 strtoull
#define _atoi64 atoll
#define _strnicmp strncasecmp
#define _stricmp strcasecmp
#define strcmpi strcasecmp
#define _wcsicmp wcscasecmp
#define _wcsnicmp wcsncasecmp
#define _isnan std::isnan
#define _finite std::isfinite
#define strtok_s strtok_r
