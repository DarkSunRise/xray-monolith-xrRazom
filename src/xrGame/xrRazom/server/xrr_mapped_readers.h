#pragma once

#include "xrr_headless.h"

namespace xrr_simulation
{
// A read-only view keeps its mapping alive until UnmapViewOfFile. A loose
// OMF library can keep hundreds of these views for the life of a process.
// The reader never needs to map a second range. Leave archive mappings
// (shared by several readers) and writable files with their original owners.
inline void mapped_reader_ready(HANDLE& file, HANDLE& mapping)
{
    if (!no_device()) return;
    CloseHandle(mapping);
    CloseHandle(file);
    mapping = file = nullptr;
}
}
