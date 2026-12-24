#include "xr_alloc.h"
#include "lj_def.h"
#include "lj_arch.h"

#define WIN32_LEAN_AND_MEAN
#include <windows.h>

typedef long (*PNTAVM)(HANDLE handle, void **addr, ULONG zbits,
		       size_t *size, ULONG alloctype, ULONG prot);
extern PNTAVM ntavm;
/* Number of top bits of the lower 32 bits of an address that must be zero.
** Apparently 0 gives us full 64 bit addresses and 1 gives us the lower 2GB.
*/
#define NTAVM_ZEROBITS		1

#define MAX_SIZE_T		(~(size_t)0)
#define MFAIL			((void *)(MAX_SIZE_T))

// Луаджит выделяет память кусками, кратными 128К
// Поэтому сделаю два пула по эти размеры
#define CHUNK_SIZE (64 * 1024)
#define CHUNK_COUNT 8192

#define CHUNKS_FROM_SIZE(x) ((x + CHUNK_SIZE - 1) / CHUNK_SIZE)

static int inited = 0;
static int demand_commit = 0;
static SRWLOCK pool_lock = SRWLOCK_INIT;
void* g_heap;
char g_heapMap[CHUNK_COUNT + 1];
char* g_firstFreeChunk;
char* find_free(int size);

//#define DEBUG_MEM
#ifdef DEBUG_MEM
static char buf[100];
void dump_map(void* ptr, size_t size, char c);
#endif

void XR_INIT()
{
	if (inited)
		return;
	g_heap = NULL;
	size_t size = CHUNK_SIZE * CHUNK_COUNT;
	long st = ntavm(INVALID_HANDLE_VALUE, &g_heap, NTAVM_ZEROBITS, &size,
	                demand_commit ? MEM_RESERVE : (MEM_RESERVE|MEM_COMMIT), PAGE_READWRITE);
	if (st < 0 || !g_heap || size < CHUNK_SIZE * CHUNK_COUNT) {
		g_heap = NULL;
		return;
	}

	for (int i = 0; i < CHUNK_COUNT; i++)
		g_heapMap[i] = 'x';
	g_heapMap[CHUNK_COUNT] = 0;
	g_firstFreeChunk = g_heapMap;

#ifdef DEBUG_MEM	
	sprintf(buf, "XR_INIT create_block %p result=%X\r\n", g_heap, st);
	OutputDebugString(buf);
#endif
	inited = 1;
}

void* XR_MMAP(size_t size)
{
#ifdef DEBUG_MEM
	sprintf(buf, "XR_MMAP(%Iu)", size);
	OutputDebugString(buf);
#endif
	if (!g_heap || !size || size > CHUNK_SIZE * CHUNK_COUNT) return MFAIL;
	if (demand_commit) AcquireSRWLockExclusive(&pool_lock);
	int chunks = (int)CHUNKS_FROM_SIZE(size);
	char* s = find_free(chunks);
	void* ptr = MFAIL;
	if (s != NULL) {
		ptr = (char*)g_heap + CHUNK_SIZE * (s - g_heapMap);
		// Keep the full low-address reservation. Publish a run only after
		// every page is committed, so failed allocations can be retried.
		if (demand_commit && !VirtualAlloc(ptr, chunks * CHUNK_SIZE, MEM_COMMIT, PAGE_READWRITE)) {
			ReleaseSRWLockExclusive(&pool_lock);
			return MFAIL;
		}
		for (int i = 0; i < chunks; i++)
			s[i] = 'a';
		if (s == g_firstFreeChunk)
			g_firstFreeChunk = find_free(1);
	}
	if (demand_commit) ReleaseSRWLockExclusive(&pool_lock);
#ifdef DEBUG_MEM
	sprintf(buf, " ptr=%p chunks %d\r\n", ptr, chunks);
	OutputDebugString(buf);
	dump_map(ptr, size, 'U');
#endif
	return ptr;
}

// Судя по комментарию к CALL_MUNMAP, луаджит может объединять выделенные ему чанки
// и освобождать их как один. Надеюсь он не слепит вместе чанки из разных пулов
void XR_DESTROY(void* ptr, size_t size)
{
#ifdef DEBUG_MEM
	sprintf(buf, "XR_DESTROY(ptr=%p, size=%Iu)", ptr, size);
	OutputDebugString(buf);
#endif
	if (!size) return;
	char* s = g_heapMap + ((char*)ptr - (char*)g_heap) / CHUNK_SIZE;
	int count = (int)CHUNKS_FROM_SIZE(size);
	// Windows LuaJIT requests 128 KiB multiples, including direct maps.
	// Return whole pages on state teardown, retaining the address range.
	if (demand_commit) {
		AcquireSRWLockExclusive(&pool_lock);
		VirtualFree(ptr, count * CHUNK_SIZE, MEM_DECOMMIT);
	}
	for (int i = 0; i < count; i++)
		s[i] = 'x';
	if (s < g_firstFreeChunk || !g_firstFreeChunk)
		g_firstFreeChunk = s;
	if (demand_commit) ReleaseSRWLockExclusive(&pool_lock);
#ifdef DEBUG_MEM	
	dump_map(ptr, size, 'X');
#endif
}

// Находит подряд идущие свободные чанки количеством size, начиная с первого свободного
// Возвращает указатель на группу из heapMap или NULL, если найти не удалось
char* find_free(int size)
{
	char* p = g_firstFreeChunk;
	if (!p) return NULL;

	int count = 0;
	while (*p != '\0') {
		if (*p == 'x')
			count++;
		else
			count = 0;
		p++;
		if (count >= size)
			return p - count;
	}
	return NULL;
}

/* Diagnostics only, off the allocation path. Count actual committed regions,
** including pages that Windows may have declined to decommit. */
size_t XR_POOL_COMMITTED(void)
{
	if (!g_heap) return 0;
	if (demand_commit) AcquireSRWLockShared(&pool_lock);
	size_t committed = 0;
	char* end = (char*)g_heap + CHUNK_COUNT * CHUNK_SIZE;
	for (char* p = (char*)g_heap; p < end; ) {
		MEMORY_BASIC_INFORMATION info;
		if (!VirtualQuery(p, &info, sizeof(info)) || info.AllocationBase != g_heap ||
		    !info.RegionSize || info.RegionSize > (size_t)(end - p)) {
			committed = (size_t)-1;
			break;
		}
		if (info.State == MEM_COMMIT) committed += info.RegionSize;
		p += info.RegionSize;
	}
	if (demand_commit) ReleaseSRWLockShared(&pool_lock);
	return committed;
}

void XR_EARLY_INIT(int on_demand)
{
	if (!inited) demand_commit = on_demand;
	ntavm = (PNTAVM)GetProcAddress(GetModuleHandleA("ntdll.dll"),
	                               "NtAllocateVirtualMemory");
	XR_INIT();
}

static 	char temp[1025];
void dump_map(void* ptr, size_t size, char c)
{
#ifdef DEBUG_MEM
	OutputDebugString("heap:\r\n|-------|-------|-------|-------|-------|-------|-------|-------|-------|-------|-------|-------|-------|-------|-------|-------\r\n");
	strcpy(temp, g_heapMap);
	char *cur = temp + ((char*)ptr - (char*)g_heap) / CHUNK_SIZE;
	for (int i = 0; i < size / CHUNK_SIZE; i++)
		cur[i] = c;
	
	for (int i = 0; i < 8; i++)
	{
		char a = temp[i * 128 + 128];
		temp[i * 128 + 128] = '\0';
		OutputDebugString(temp + i * 128);
		temp[i * 128 + 128] = a;
		OutputDebugString("\r\n");
	}
	OutputDebugString("--------------------------------------------------------------------------------------------------------------------------------\r\n");
#endif
}
