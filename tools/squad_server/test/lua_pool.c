/* Build with xr_alloc.c in the x64 developer prompt. No game files needed. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include "xr_alloc.h"

/* In the game this symbol comes from lj_alloc.c. */
typedef long (*PNTAVM)(HANDLE, void**, ULONG, size_t*, ULONG, ULONG);
PNTAVM ntavm;

#define POOL (512u * 1024 * 1024)
#define UNIT (128u * 1024)
#define FAILED_MAP ((void*)~(size_t)0)
#define CHECK(expr) do { if (!(expr)) { fprintf(stderr, "line %d failed: %s\n", __LINE__, #expr); return 1; } } while (0)

static size_t committed(char* base)
{
    size_t bytes = 0;
    for (char* p = base; p < base + POOL; ) {
        MEMORY_BASIC_INFORMATION info;
        if (!VirtualQuery(p, &info, sizeof(info)) || info.AllocationBase != base ||
            !info.RegionSize || (info.State != MEM_RESERVE && info.State != MEM_COMMIT))
            return (size_t)-1;
        if (info.State == MEM_COMMIT) bytes += info.RegionSize;
        p += info.RegionSize;
    }
    return XR_POOL_COMMITTED() == bytes ? bytes : (size_t)-1;
}

int main(int argc, char** argv)
{
    int demand = argc == 2 && !strcmp(argv[1], "demand");
    CHECK(demand || (argc == 2 && !strcmp(argv[1], "eager")));
    XR_EARLY_INIT(demand);
    XR_INIT(); /* Subsequent VMs share the same reservation. */
    CHECK(XR_MMAP(0) == FAILED_MAP && XR_MMAP(POOL + 1) == FAILED_MAP);

    char* a = XR_MMAP(UNIT);
    CHECK(a != FAILED_MAP && (size_t)a + POOL <= (size_t)1 << 31);
    char* b = XR_MMAP(UNIT);
    char* c = XR_MMAP(UNIT);
    CHECK(b == a + UNIT && c == b + UNIT);
    memset(a, 0x11, UNIT);
    memset(b, 0x22, UNIT);
    memset(c, 0x33, UNIT);
    CHECK(committed(a) == (demand ? UNIT * 3 : POOL));
    XR_DESTROY(b, UNIT);
    CHECK(committed(a) == (demand ? UNIT * 2 : POOL));
    CHECK(a[UNIT - 1] == 0x11 && c[0] == 0x33);
    CHECK(XR_MMAP(UNIT) == b);
    memset(b, 0x44, UNIT);
    CHECK(a[UNIT - 1] == 0x11 && c[0] == 0x33);
    XR_DESTROY(a, UNIT * 3); /* LuaJIT can return a merged range. */
    CHECK(committed(a) == (demand ? 0 : POOL));

    CHECK(XR_MMAP(POOL) == a);
    CHECK(committed(a) == POOL && XR_MMAP(UNIT) == FAILED_MAP);
    a[0] = a[POOL - 1] = 0x55;
    XR_DESTROY(a + UNIT, POOL - UNIT);
    CHECK(a[0] == 0x55 && committed(a) == (demand ? UNIT : POOL));
    XR_DESTROY(a, UNIT);
    CHECK(committed(a) == (demand ? 0 : POOL));
    printf("PASS %s, 512 MiB range preserved\n", argv[1]);
    return 0;
}
