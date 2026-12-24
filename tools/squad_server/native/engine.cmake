if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT CMAKE_CXX_COMPILER_ID MATCHES "Clang")
    message(FATAL_ERROR "The POSIX build uses Linux x86-64 with Clang's MS C++ extensions.")
endif()
find_package(Python3 REQUIRED COMPONENTS Interpreter)
find_package(TBB REQUIRED COMPONENTS tbb)
set(overlay "${CMAKE_BINARY_DIR}/case.json")
execute_process(COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/clang_vfs.py"
    "${overlay}" "${engine}" "${PROJECT_SOURCE_DIR}/sdk/include"
    COMMAND_ERROR_IS_FATAL ANY)

add_library(xr_build INTERFACE)
target_compile_features(xr_build INTERFACE cxx_std_20)
target_compile_definitions(xr_build INTERFACE PURE_ALLOC NDEBUG M_VISUAL _M_AMD64 XRAY_STATIC_BUILD S3_NATIVE)
target_compile_options(xr_build INTERFACE
    -fms-extensions -ferror-limit=95 -fdelayed-template-parsing -fdeclspec -fno-operator-names -mavx
    -ffunction-sections -fdata-sections -ivfsoverlay "${overlay}"
    -Wno-ignored-attributes -Wno-unknown-pragmas -Wno-pragma-pack -Wno-invalid-source-encoding
    -Wno-microsoft -Wno-deprecated-declarations -Wno-format-security -Wno-parentheses
    -Wno-inconsistent-missing-override -Wno-unused-value -Wno-invalid-constexpr)
target_include_directories(xr_build INTERFACE "${engine}" "${engine}/3rd party" "${PROJECT_SOURCE_DIR}/sdk/include")
target_link_libraries(xr_build INTERFACE TBB::tbb Threads::Threads)
target_link_options(xr_build INTERFACE -Wl,--gc-sections)

function(xr_library target folder)
    set(sources ${ARGN})
    list(TRANSFORM sources PREPEND "${engine}/${folder}/")
    add_library(${target} STATIC ${sources})
    target_include_directories(${target} PRIVATE "${engine}/${folder}")
    target_link_libraries(${target} PUBLIC xr_build)
    target_precompile_headers(${target} PRIVATE "${engine}/${folder}/stdafx.h")
endfunction()

xr_library(xrCore xrCore
    clsid.cpp cpuid.cpp crc32.cpp dump_string.cpp FileSystem.cpp file_stream_reader.cpp
    FS.cpp FTimer.cpp LocatorAPI.cpp LocatorAPI_auth.cpp LocatorAPI_defs.cpp
    Lock.cpp log.cpp LzHuf.cpp lzo_compressor.cpp
    platform/runtime.cpp platform/threads.cpp mezz_stringbuffer.cpp Model.cpp NET_utils.cpp ppmd_compressor.cpp
    rt_compressor.cpp rt_compressor9.cpp rt_lzo1x_1.cpp rt_lzo1x_9x.cpp rt_lzo1x_d1.cpp
    rt_lzo1x_d2.cpp rt_lzo1x_d3.cpp rt_lzo_init.cpp ScopeLock.cpp stream_reader.cpp
    string_concatenations.cpp xrCore.cpp xrDebugNew.cpp xrMemory.cpp
    xrMemory_POOL.cpp xrMemory_pso_Copy.cpp xrMemory_pso_Fill.cpp xrMemory_pso_Fill32.cpp
    xrMemory_subst_msvc.cpp xrParams.cpp xrsharedmem.cpp xrstring.cpp xrSyncronize.cpp
    Xr_ini.cpp xr_shared.cpp xr_trims.cpp _compressed_normal.cpp _math.cpp _sphere.cpp
    _std_extensions.cpp DateTime.cpp platform/files.cpp platform/encoding.cpp)
set_source_files_properties("${engine}/xrCore/platform/files.cpp" "${engine}/xrCore/platform/encoding.cpp" PROPERTIES SKIP_PRECOMPILE_HEADERS ON)
target_compile_definitions(xrCore PRIVATE XRCORE_EXPORTS)
target_include_directories(xrCore PUBLIC "${engine}/xrCore")

if(BUILD_TESTING)
    add_executable(s3_shared_blocks ../test/shared_blocks.cpp)
    target_link_libraries(s3_shared_blocks PRIVATE xrCore)
    add_test(NAME shared_blocks COMMAND s3_shared_blocks)
    add_executable(s3_core_test core_test.cpp)
    target_link_libraries(s3_core_test PRIVATE xrCore)
    add_test(NAME core_native COMMAND s3_core_test)
    set_tests_properties(core_native PROPERTIES TIMEOUT 20)
endif()
