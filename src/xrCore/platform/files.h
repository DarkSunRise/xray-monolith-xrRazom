#pragma once
#include <fcntl.h>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <cstdint>
#include <sys/stat.h>
#include <utime.h>
#include <unistd.h>
#include <string>

constexpr unsigned GENERIC_READ = 1;
constexpr unsigned GENERIC_WRITE = 2;
constexpr unsigned FILE_SHARE_READ = 1;
constexpr unsigned FILE_SHARE_WRITE = 2;
constexpr unsigned OPEN_EXISTING = 3;
constexpr unsigned CREATE_ALWAYS = 2;
constexpr unsigned CREATE_NEW = 1;
constexpr unsigned OPEN_ALWAYS = 4;
constexpr unsigned FILE_ATTRIBUTE_READONLY = 1;
constexpr unsigned FILE_ATTRIBUTE_NORMAL = 128;
constexpr unsigned FILE_ATTRIBUTE_DIRECTORY = 16;
constexpr unsigned FILE_ATTRIBUTE_HIDDEN = 2;
constexpr unsigned FILE_FLAG_NO_BUFFERING = 0x20000000u;
constexpr unsigned FILE_FLAG_SEQUENTIAL_SCAN = 0x08000000u;
constexpr unsigned PAGE_READWRITE = 1;
constexpr unsigned PAGE_READONLY = 2;
constexpr unsigned FILE_MAP_READ = 1;
constexpr unsigned FILE_MAP_ALL_ACCESS = 2;
constexpr unsigned FILE_BEGIN = SEEK_SET;
constexpr unsigned FILE_CURRENT = SEEK_CUR;
constexpr unsigned FILE_END = SEEK_END;
constexpr DWORD INVALID_SET_FILE_POINTER = 0xffffffffu;
constexpr DWORD INVALID_FILE_SIZE = 0xffffffffu;
constexpr DWORD INVALID_FILE_ATTRIBUTES = 0xffffffffu;
constexpr int O_BINARY = 0;
constexpr int _O_BINARY = 0;
constexpr int _O_RDONLY = O_RDONLY;
constexpr int _O_WRONLY = O_WRONLY;
constexpr int _O_CREAT = O_CREAT;
constexpr int _O_TRUNC = O_TRUNC;
constexpr int _SH_DENYNO = 0;
constexpr int SH_DENYWR = 1;
constexpr int _SH_DENYWR = SH_DENYWR;
constexpr int _S_IREAD = S_IRUSR;
constexpr int _S_IWRITE = S_IWUSR;
constexpr int _A_SUBDIR = FILE_ATTRIBUTE_DIRECTORY;
constexpr int _A_HIDDEN = FILE_ATTRIBUTE_HIDDEN;
constexpr int _A_RDONLY = FILE_ATTRIBUTE_READONLY;
constexpr int _A_SYSTEM = 4;
constexpr int _A_NORMAL = 0;
constexpr int MAX_COMPUTERNAME_LENGTH = 255;
using __time64_t = std::time_t;
using __time32_t = std::int32_t;
inline __time64_t _time64(__time64_t* out) { return std::time(out); }
inline __time32_t _time32(__time32_t* out)
{
    auto t = static_cast<__time32_t>(std::time(nullptr));
    if (out) *out = t;
    return t;
}
inline tm* _localtime64(const __time64_t* t)
{
    thread_local tm result;
    return localtime_r(t, &result);
}
using _utimbuf = utimbuf;

struct _finddata_t
{
    unsigned attrib;
    std::time_t time_create, time_access, time_write;
    std::int64_t size;
    char name[260];
};

namespace xr::posix
{
// The X-Ray virtual namespace is case-insensitive and uses backslashes.
// Convert at the OS boundary only. Archive keys and saved paths stay intact.
std::string path(const char* engine_path);
bool entries(const char* directory, std::vector<_finddata_t>& out);
bool is_directory(const char* path);
int open_file(const char* file, int flags, int mode = 0666);
int unlink_file(const char* file);
int rename_file(const char* from, const char* to);
FILE* open_stream(const char* file, const char* mode);
bool unmap(void* ptr, size_t length);
}

void _splitpath(const char* path, char* drive, char* directory, char* filename, char* extension);
int _splitpath_s(const char* path, char* drive, size_t drive_size, char* directory, size_t directory_size,
    char* filename, size_t filename_size, char* extension, size_t extension_size);
int _sopen(const char* path, int flags, int share, int mode = 0666);
int _sopen_s(int* out, const char* path, int flags, int share, int mode);
int _mkdir(const char* path);
int _rmdir(const char* path);
int _access(const char* path, int mode);
int _utime(const char* path, const struct utimbuf* t);
int _filelength(int fd);
inline int filelength(int fd) { return _filelength(fd); }
int _read(int fd, void* data, unsigned size);
int _write(int fd, const void* data, unsigned size);
inline int _close(int fd) { return ::close(fd); }
inline FILE* _fdopen(int fd, const char* mode) { return fd < 0 ? nullptr : fdopen(fd, mode); }
inline DWORD GetLastError() { return static_cast<DWORD>(errno); }
HANDLE CreateFile(const char*, DWORD access, DWORD share, void*, DWORD creation, DWORD attributes, HANDLE);
inline HANDLE CreateFileA(const char* name, DWORD access, DWORD share, void* sa, DWORD creation, DWORD attributes, HANDLE hint)
{
    return CreateFile(name, access, share, sa, creation, attributes, hint);
}
DWORD GetFileSize(HANDLE file, DWORD* high);
DWORD SetFilePointer(HANDLE file, LONG offset, LONG* high, DWORD origin);
bool ReadFile(HANDLE file, void* buffer, DWORD bytes, DWORD* count, void* overlap);
bool WriteFile(HANDLE file, const void* buffer, DWORD bytes, DWORD* count, void* overlap);
bool FlushFileBuffers(HANDLE file);
HANDLE CreateFileMapping(HANDLE file, void*, DWORD page, DWORD high, DWORD low, const char* name);
void* MapViewOfFile(HANDLE mapping, DWORD access, DWORD high, DWORD low, size_t length);
DWORD GetFileAttributes(const char* file);
bool SetFileAttributes(const char* file, DWORD attributes);
