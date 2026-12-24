#pragma once

#include "xrr_headless.h"
#include <luabind/adopt_policy.hpp>
#include <memory>

namespace xrr_simulation
{
using FileNames = xr_vector<LPSTR>;

// luabind copies the wrapper returned by file_list_open. Finalize only
// the last copy, including when a mod forgets to call Free on a list.
inline std::shared_ptr<FileNames> own_file_list(FileNames* list)
{
    if (!list || !no_device()) return {};
    return {list, [](FileNames* value) { FS.file_list_close(value); }};
}

inline void close_reader(CLocatorAPI* fs, IReader* reader)
{
    fs->r_close(reader);
}

inline luabind::class_<CLocatorAPI> filesystem_binding()
{
    const auto at_path = static_cast<IReader* (CLocatorAPI::*)(LPCSTR, LPCSTR)>(&CLocatorAPI::r_open);
    const auto at_name = static_cast<IReader* (CLocatorAPI::*)(LPCSTR)>(&CLocatorAPI::r_open);
    // The file activity debugger tracks explicit FS.r_close calls.
    if (!no_device() || FS.m_Flags.test(CLocatorAPI::flDumpFileActivity))
    {
        return luabind::class_<CLocatorAPI>("FS")
            .def("r_open", at_path).def("r_open", at_name)
            .def("r_close", static_cast<void (CLocatorAPI::*)(IReader*&)>(&CLocatorAPI::r_close));
    }

    // Transfer only readers opened by Lua. Callback arguments owned by
    // the engine keep their original binding. An explicit close takes
    // ownership back from Lua before calling the normal FS destructor.
    return luabind::class_<CLocatorAPI>("FS")
        .def("r_open", at_path, luabind::adopt<luabind::result>())
        .def("r_open", at_name, luabind::adopt<luabind::result>())
        .def("r_close", &close_reader, luabind::adopt<2>());
}
}
