#include "posix.h"
#include <iconv.h>

namespace
{
const char* charset(unsigned cp)
{
    switch (cp)
    {
    case CP_UTF8: return "UTF-8";
    case 0:
    case 1251: return "WINDOWS-1251";
    default: errno = EINVAL; return nullptr;
    }
}

template<typename In, typename Out>
int convert(const char* from, const char* to, const In* src, int n, Out* out, int size,
    const char* substitute = nullptr, int* used = nullptr)
{
    if (used) *used = 0;
    if (!from || !to || !src || !n || n < -1 || size < 0 || (size && !out))
    {
        errno = EINVAL;
        return 0;
    }
    const size_t count = n == -1 ? std::char_traits<In>::length(src) + 1 : size_t(n);
    auto codec = iconv_open(to, from);
    if (codec == iconv_t(-1)) return 0;
    size_t left = count * sizeof(In);
    char* input = reinterpret_cast<char*>(const_cast<In*>(src));
    size_t written = 0;
    char buffer[1024];
    while (left)
    {
        auto* output = size ? reinterpret_cast<char*>(out) + written : buffer;
        size_t space = size ? size_t(size) * sizeof(Out) - written : sizeof(buffer);
        auto available = space;
        auto status = iconv(codec, &input, &left, &output, &space);
        written += available - space;
        if (status != size_t(-1) || (!size && errno == E2BIG)) continue;
        if (sizeof(In) == sizeof(wchar_t) && errno == EILSEQ && space && substitute)
        {
            if (size) *output = *substitute;
            ++written;
            left -= sizeof(In);
            input += sizeof(In);
            if (used) *used = 1;
            continue;
        }
        iconv_close(codec);
        return 0;
    }
    iconv_close(codec);
    return written / sizeof(Out) > INT_MAX ? 0 : int(written / sizeof(Out));
}
}

int MultiByteToWideChar(unsigned cp, unsigned, const char* src, int n, wchar_t* dst, int size)
{
    return convert(charset(cp), "WCHAR_T", src, n, dst, size);
}

int WideCharToMultiByte(unsigned cp, unsigned, const wchar_t* src, int n, char* dst, int size,
    const char* replacement, int* used)
{
    return convert("WCHAR_T", charset(cp), src, n, dst, size,
        cp == CP_UTF8 ? nullptr : (replacement ? replacement : "?"), used);
}
