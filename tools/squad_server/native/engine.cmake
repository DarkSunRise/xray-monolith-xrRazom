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

function(xr_project module)
    set(project "${engine}/${module}/${module}.vcxproj")
    set(reader "${CMAKE_CURRENT_LIST_DIR}/project_sources.py")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${project}" "${reader}")
    execute_process(COMMAND "${Python3_EXECUTABLE}" "${reader}" "${project}" ${ARGN}
        OUTPUT_VARIABLE units COMMAND_ERROR_IS_FATAL ANY)
    add_library(${module} STATIC ${units})
    target_include_directories(${module} PRIVATE "${engine}/${module}")
    target_link_libraries(${module} PUBLIC xrCore)
    file(GLOB pch "${engine}/${module}/[Ss]td[Aa]fx.h")
    target_precompile_headers(${module} PRIVATE "${pch}")
endfunction()

xr_project(xrCDB)
target_compile_definitions(xrCDB PRIVATE XRCDB_EXPORTS)
xr_project(xrXMLParser)
target_compile_definitions(xrXMLParser PRIVATE XRXMLPARSER_EXPORTS)
xr_project(xrPhysics)
target_compile_definitions(xrPhysics PRIVATE XRPHYSICS_EXPORTS)
target_link_libraries(xrPhysics PUBLIC s3_ode xrCDB)

find_package(PkgConfig REQUIRED)
pkg_check_modules(LUAJIT REQUIRED IMPORTED_TARGET luajit)
set(bind "${engine}/3rd party/luabind")
file(GLOB bind_sources CONFIGURE_DEPENDS "${bind}/luabind/src/*.cpp")
add_library(luabind STATIC ${bind_sources})
target_compile_definitions(luabind PRIVATE LUABIND_BUILDING LUABIND_NO_EXCEPTIONS)
target_precompile_headers(luabind PRIVATE <limits> <cstring>)
target_include_directories(luabind PUBLIC "${bind}" PRIVATE "${bind}/luabind/src")
target_link_libraries(luabind PUBLIC xrCore PkgConfig::LUAJIT)
xr_project(xrParticles)
target_compile_definitions(xrParticles PRIVATE XR_PARTICLES_EXPORTS)
target_include_directories(xrParticles PRIVATE "${engine}/xrEngine")

if(BUILD_TESTING)
    add_executable(s3_sim_test simulation_test.cpp)
    target_compile_definitions(s3_sim_test PRIVATE LUABIND_NO_ERROR_CHECKING LUABIND_NO_EXCEPTIONS
        BOOST_NO_EXCEPTIONS LUABIND_DONT_COPY_STRINGS)
    target_link_libraries(s3_sim_test PRIVATE xrPhysics xrXMLParser luabind)
    add_test(NAME simulation_native COMMAND s3_sim_test)
    set_tests_properties(simulation_native PROPERTIES TIMEOUT 20)
endif()
