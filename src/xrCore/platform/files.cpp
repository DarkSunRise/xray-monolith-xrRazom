#include "posix.h"
#include <dirent.h>
#include <sys/file.h>
#include <sys/mman.h>
#include <unordered_map>

namespace
{
struct File final : xr::posix::Resource
{
    const int fd;
    const bool writable;
    explicit File(int fd, bool writable) : fd(fd), writable(writable) {}
    ~File() override { ::close(fd); }
};
int descriptor(HANDLE handle)
{
    if (!handle || handle == INVALID_HANDLE_VALUE) { errno = EBADF; return -1; }
    return static_cast<File*>(handle)->fd;
}
std::string fold(std::string s)
{
    for (auto& ch : s)
        if (ch >= 'A' && ch <= 'Z') ch += 'a' - 'A';
    return s;
}
struct Spelling
{
    std::shared_mutex mutex;
    std::unordered_map<std::string, std::string> paths;
};
Spelling& spellings()
{
    static Spelling names;
    return names;
}
std::string normalize(const char* raw)
{
    std::string s(raw);
    std::replace(s.begin(), s.end(), '\\', '/');
    if (s.empty() || s.front() != '/')
    {
        char cwd[PATH_MAX];
        if (getcwd(cwd, sizeof(cwd))) s = std::string(cwd) + '/' + s;
    }
    s.erase(std::unique(s.begin(), s.end(), [](char a, char b) { return a == '/' && a == b; }), s.end());
    while (s.size() > 1 && s.back() == '/') s.pop_back();
    return s;
}
}

namespace xr::posix
{
std::string path(const char* engine_path)
{
    auto s = normalize(engine_path);
    // Keep dotted paths and symlinks intact. The VFS supplies the spelling
    // of existing entries at scan time. A new file needs its parent's case.
    auto& names = spellings();
    std::shared_lock lock(names.mutex);
    auto key = fold(s);
    for (;;)
    {
        if (const auto i = names.paths.find(key); i != names.paths.end())
            return i->second + s.substr(key.size());
        const auto sep = key.rfind('/');
        if (sep == std::string::npos || sep == 0) break;
        key.resize(sep);
    }
    return s;
}

bool entries(const char* directory, std::vector<_finddata_t>& out)
{
    const auto name = path(directory);
    DIR* raw = opendir(name.empty() ? "." : name.c_str());
    if (!raw) return false;
    std::unique_ptr<DIR, decltype(&closedir)> dir(raw, closedir);
    std::vector<std::pair<std::string, std::string>> aliases;
    const auto prefix = name.empty() || name == "/" ? name : name + "/";
    while (auto* entry = readdir(raw))
    {
        auto* n = entry->d_name;
        if (!strcmp(n, ".") || !strcmp(n, "..")) continue;
        struct stat st{};
        if (fstatat(dirfd(raw), n, &st, 0) != 0) continue;
        if (!S_ISREG(st.st_mode) && !S_ISDIR(st.st_mode)) continue;
        _finddata_t row{};
        if (strcpy_s(row.name, n)) { errno = ENAMETOOLONG; return false; }
        row.size = st.st_size;
        row.attrib = S_ISDIR(st.st_mode) ? _A_SUBDIR : _A_NORMAL;
        row.time_access = st.st_atime;
        row.time_create = st.st_ctime;
        row.time_write = st.st_mtime;
        out.push_back(row);
        const auto real = prefix + n;
        const auto key = fold(real);
        if (key != real) aliases.emplace_back(key, real);
    }
    if (!aliases.empty())
    {
        auto& names = spellings();
        std::unique_lock lock(names.mutex);
        for (auto& [key, real] : aliases) names.paths.insert_or_assign(std::move(key), std::move(real));
    }
    return true;
}

bool is_directory(const char* file)
{
    struct stat value{};
    return stat(path(file).c_str(), &value) == 0 && S_ISDIR(value.st_mode);
}
int open_file(const char* file, int flags, int mode)
{
    return open(path(file).c_str(), flags | O_CLOEXEC, mode);
}
int unlink_file(const char* file) { return unlink(path(file).c_str()); }
int rename_file(const char* from, const char* to) { return rename(path(from).c_str(), path(to).c_str()); }
FILE* open_stream(const char* file, const char* mode) { return fopen(path(file).c_str(), mode); }
bool unmap(void* ptr, size_t length) { return ptr && length && munmap(ptr, length) == 0; }
}

int _mkdir(const char* s) { return mkdir(xr::posix::path(s).c_str(), 0777); }
int _rmdir(const char* s) { return rmdir(xr::posix::path(s).c_str()); }
int _access(const char* s, int mode) { return access(xr::posix::path(s).c_str(), mode); }
int _utime(const char* s, const struct utimbuf* t) { return utime(xr::posix::path(s).c_str(), t); }
void _splitpath(const char* s, char* drive, char* directory, char* filename, char* extension)
{
    _splitpath_s(s, drive, drive ? _MAX_DRIVE : 0, directory, directory ? _MAX_DIR : 0,
        filename, filename ? _MAX_FNAME : 0, extension, extension ? _MAX_EXT : 0);
}
int _splitpath_s(const char* s, char* drive, size_t drive_size, char* directory, size_t directory_size,
    char* filename, size_t filename_size, char* extension, size_t extension_size)
{
    // Match the narrow CRT API, preserving the separators used by the VFS.
    if (!s || bool(drive) != bool(drive_size) || bool(directory) != bool(directory_size) ||
        bool(filename) != bool(filename_size) || bool(extension) != bool(extension_size)) return EINVAL;
    const std::string value(s);
    size_t base = value.size() >= 2 && value[1] == ':' ? 2 : 0;
    auto first = value.find_last_of("/\\");
    first = first == std::string::npos ? base : first + 1;
    auto dot = value.rfind('.');
    if (dot == std::string::npos || dot < first) dot = value.size();
    if ((drive && strcpy_s(drive, drive_size, value.substr(0, base).c_str())) ||
        (directory && strcpy_s(directory, directory_size, value.substr(base, first - base).c_str())) ||
        (filename && strcpy_s(filename, filename_size, value.substr(first, dot - first).c_str())) ||
        (extension && strcpy_s(extension, extension_size, value.c_str() + dot)))
    {
        if (drive) drive[0] = 0;
        if (directory) directory[0] = 0;
        if (filename) filename[0] = 0;
        if (extension) extension[0] = 0;
        return ERANGE;
    }
    return 0;
}

int _sopen(const char* name, int flags, int share, int mode)
{
    if (share != SH_DENYWR) return xr::posix::open_file(name, flags, mode);
    const int fd = xr::posix::open_file(name, flags & ~O_TRUNC, mode);
    if (fd < 0) return fd;
    if (flock(fd, LOCK_EX | LOCK_NB) || ((flags & O_TRUNC) && ftruncate(fd, 0)))
    {
        const int error = errno;
        close(fd);
        errno = error;
        return -1;
    }
    return fd;
}
int _sopen_s(int* out, const char* name, int flags, int share, int mode)
{
    if (!out) return EINVAL;
    *out = _sopen(name, flags, share, mode);
    return *out < 0 ? errno : 0;
}
int _filelength(int fd)
{
    struct stat st{};
    if (fstat(fd, &st)) return -1;
    if (st.st_size > INT_MAX) { errno = EOVERFLOW; return -1; }
    return static_cast<int>(st.st_size);
}

namespace
{
template<class T, class Io>
int transfer(int fd, T* data, unsigned size, Io io)
{
    if (size > INT_MAX) { errno = EOVERFLOW; return -1; }
    int done = 0;
    while (unsigned(done) < size)
    {
        const ssize_t n = io(fd, data + done, size - done);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return n < 0 && !done ? -1 : done;
        done += int(n);
    }
    return done;
}
}
int _read(int fd, void* data, unsigned size) { return transfer(fd, static_cast<char*>(data), size, ::read); }
int _write(int fd, const void* data, unsigned size) { return transfer(fd, static_cast<const char*>(data), size, ::write); }

HANDLE CreateFile(const char* name, DWORD access, DWORD share, void*, DWORD creation, DWORD, HANDLE)
{
    int flags = access & GENERIC_WRITE ? (access & GENERIC_READ ? O_RDWR : O_WRONLY) : O_RDONLY;
    switch (creation)
    {
    case CREATE_ALWAYS: flags |= O_CREAT | O_TRUNC; break;
    case CREATE_NEW: flags |= O_CREAT | O_EXCL; break;
    case OPEN_ALWAYS: flags |= O_CREAT; break;
    case OPEN_EXISTING: break;
    default: errno = EINVAL; return INVALID_HANDLE_VALUE;
    }
    int fd = _sopen(name, flags, (share & FILE_SHARE_WRITE) || !(access & GENERIC_WRITE) ? _SH_DENYNO : SH_DENYWR);
    if (fd < 0) return INVALID_HANDLE_VALUE;
    return new File(fd, (access & GENERIC_WRITE) != 0);
}
DWORD GetFileSize(HANDLE file, DWORD* high)
{
    struct stat st{};
    if (fstat(descriptor(file), &st) < 0) return INVALID_FILE_SIZE;
    if (high) *high = DWORD(uint64_t(st.st_size) >> 32);
    else if (uint64_t(st.st_size) >= INVALID_FILE_SIZE) { errno = EOVERFLOW; return INVALID_FILE_SIZE; }
    return static_cast<DWORD>(st.st_size);
}
DWORD SetFilePointer(HANDLE file, LONG offset, LONG* high, DWORD origin)
{
    const auto distance = high ? int64_t(*high) * (1LL << 32) + uint32_t(offset) : int64_t(offset);
    const auto result = lseek(descriptor(file), distance, origin);
    if (result < 0) return INVALID_SET_FILE_POINTER;
    if (high) *high = LONG(result >> 32);
    return DWORD(result);
}
bool ReadFile(HANDLE file, void* buffer, DWORD bytes, DWORD* count, void* overlap)
{
    if (overlap || !count) { errno = EINVAL; return false; }
    auto n = _read(descriptor(file), buffer, bytes);
    *count = n < 0 ? 0u : unsigned(n);
    return n >= 0;
}
bool WriteFile(HANDLE file, const void* buffer, DWORD bytes, DWORD* count, void* overlap)
{
    if (overlap || !count) { errno = EINVAL; return false; }
    auto n = _write(descriptor(file), buffer, bytes);
    *count = n < 0 ? 0u : unsigned(n);
    return n >= 0;
}
bool FlushFileBuffers(HANDLE file) { return !fsync(descriptor(file)); }

HANDLE CreateFileMapping(HANDLE file, void*, DWORD page, DWORD high, DWORD low, const char* name)
{
    if (high || low || name || (page != PAGE_READONLY && page != PAGE_READWRITE)) { errno = EINVAL; return nullptr; }
    int fd = descriptor(file);
    if (fd < 0) return nullptr;
    if (page == PAGE_READWRITE && !static_cast<File*>(file)->writable) { errno = EACCES; return nullptr; }
    struct stat st{};
    if (fstat(fd, &st) || !st.st_size) return nullptr;
    int copy = fcntl(fd, F_DUPFD_CLOEXEC, 0);
    return copy < 0 ? nullptr : new File(copy, page == PAGE_READWRITE);
}
void* MapViewOfFile(HANDLE mapping, DWORD access, DWORD high, DWORD low, size_t length)
{
    const uint64_t offset = (uint64_t(high) << 32) | low;
    const int fd = descriptor(mapping);
    if (fd < 0) return nullptr;
    struct stat st{};
    if (fstat(fd, &st)) return nullptr;
    if (offset >= uint64_t(st.st_size) || length > uint64_t(st.st_size) - offset) { errno = EINVAL; return nullptr; }
    if (!length) length = st.st_size - offset;
    int prot = PROT_READ;
    if (access == FILE_MAP_ALL_ACCESS)
    {
        if (!static_cast<File*>(mapping)->writable) { errno = EACCES; return nullptr; }
        prot |= PROT_WRITE;
    }
    auto* p = mmap(nullptr, length, prot, MAP_SHARED, fd, offset);
    return p == MAP_FAILED ? nullptr : p;
}
DWORD GetFileAttributes(const char* file)
{
    struct stat st{};
    if (stat(xr::posix::path(file).c_str(), &st)) return INVALID_FILE_ATTRIBUTES;
    return (S_ISDIR(st.st_mode) ? FILE_ATTRIBUTE_DIRECTORY : FILE_ATTRIBUTE_NORMAL) |
        ((st.st_mode & S_IWUSR) ? 0 : FILE_ATTRIBUTE_READONLY);
}
bool SetFileAttributes(const char* file, DWORD attributes)
{
    const auto native = xr::posix::path(file);
    struct stat st{};
    if (stat(native.c_str(), &st)) return false;
    return !chmod(native.c_str(), attributes & FILE_ATTRIBUTE_READONLY ? st.st_mode & ~S_IWUSR : st.st_mode | S_IWUSR);
}
