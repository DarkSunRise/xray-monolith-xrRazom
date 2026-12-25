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
    # The engine asks whether `this` and references are null, reads one type as another and lets numbers overflow.
    # MSVC does what is written there. Clang takes such things for impossible and drops the questions.
    -fno-delete-null-pointer-checks -fno-strict-aliasing -fwrapv
    -ffunction-sections -fdata-sections -ivfsoverlay "${overlay}"
    -Wno-ignored-attributes -Wno-unknown-pragmas -Wno-pragma-pack -Wno-invalid-source-encoding
    -Wno-microsoft -Wno-deprecated-declarations -Wno-format-security -Wno-parentheses
    -Wno-inconsistent-missing-override -Wno-unused-value -Wno-invalid-constexpr
    # An enum with u32(-1) in it is signed for MSVC and unsigned for Clang.
    -Wtautological-unsigned-enum-zero-compare)
target_include_directories(xr_build INTERFACE "${CMAKE_CURRENT_LIST_DIR}/include" "${engine}" "${engine}/3rd party" "${PROJECT_SOURCE_DIR}/sdk/include")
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
    set(folder "${engine}/${module}")
    if(module STREQUAL "xrRazom")
        set(folder "${engine}/xrGame/xrRazom")
    endif()
    set(project "${folder}/${module}.vcxproj")
    if(module STREQUAL "xrRazom")
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${folder}/server/xrr_server.props")
    elseif(module STREQUAL "xrEngine")
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${folder}/xrr_server.props")
    endif()
    set(reader "${CMAKE_CURRENT_LIST_DIR}/project_sources.py")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${project}" "${reader}")
    execute_process(COMMAND "${Python3_EXECUTABLE}" "${reader}" "${project}" ${ARGN}
        OUTPUT_VARIABLE units COMMAND_ERROR_IS_FATAL ANY)
    add_library(${module} STATIC ${units})
    target_include_directories(${module} PRIVATE "${engine}/${module}")
    target_link_libraries(${module} PUBLIC xrCore)
    file(GLOB pch "${engine}/${module}/[Ss]td[Aa]fx.h")
    if(module STREQUAL "xrRazom")
        set(pch "${engine}/xrGame/StdAfx.h")
    endif()
    target_precompile_headers(${module} PRIVATE "$<$<COMPILE_LANGUAGE:CXX>:${pch}>")
endfunction()

xr_project(xrCDB)
target_compile_definitions(xrCDB PRIVATE XRCDB_EXPORTS)
xr_project(xrXMLParser)
target_compile_definitions(xrXMLParser PRIVATE XRXMLPARSER_EXPORTS)
xr_project(xrPhysics)
target_compile_definitions(xrPhysics PRIVATE XRPHYSICS_EXPORTS)
target_link_libraries(xrPhysics PUBLIC s3_ode xrCDB)

find_package(PkgConfig REQUIRED)
include(luajit.cmake)
set(bind "${engine}/3rd party/luabind")
file(GLOB bind_sources CONFIGURE_DEPENDS "${bind}/luabind/src/*.cpp")
add_library(luabind STATIC ${bind_sources})
target_compile_definitions(luabind PRIVATE LUABIND_BUILDING LUABIND_NO_EXCEPTIONS)
target_precompile_headers(luabind PRIVATE <limits> <cstring>)
target_include_directories(luabind PUBLIC "${bind}" PRIVATE "${bind}/luabind/src")
target_link_libraries(luabind PUBLIC xrCore s3_luajit)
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

xr_project(xrGame ../xrServerEntities/lua_studio.cpp ../xrServerEntities/script_debugger.cpp
    ../xrServerEntities/script_debugger_threads.cpp screenshot_manager.cpp screenshot_server.cpp
    configs_dumper.cpp RegistryFuncs.cpp script_implot_script.cpp)
target_include_directories(xrGame PRIVATE "${engine}/xrServerEntities" "${engine}/xrEngine")
target_link_libraries(xrGame PUBLIC luabind xrCDB xrPhysics xrXMLParser xrParticles)

target_compile_definitions(xrGame PRIVATE XRGAME_EXPORTS)
set_source_files_properties("${engine}/xrGame/level_sounds.cpp" PROPERTIES SKIP_PRECOMPILE_HEADERS ON)
target_link_libraries(xrGame PUBLIC s3_gns)
xr_project(xrEngine
    fmesh.cpp GIFResource.cpp MonitorList.cpp Device_wndproc.cpp Device_overdraw.cpp
    imgui_base.cpp imgui_base_input.cpp imgui_helper.cpp mailSlot.cpp renderdoc_integration.cpp
    Text_Console.cpp Text_Console_WndProc.cpp tntQAVI.cpp xrTheora_Stream.cpp xrTheora_Surface.cpp xrTheora_Surface_mmx.cpp
    xr_input_xinput.cpp)
target_compile_definitions(xrEngine PRIVATE ENGINE_BUILD)
target_include_directories(xrEngine PRIVATE "${engine}/xrServerEntities" "${engine}/xrGame")
target_link_libraries(xrEngine PUBLIC xrCDB luabind xrPhysics xrXMLParser xrParticles s3_gns)
xr_project(xrNetServer)
target_compile_definitions(xrNetServer PRIVATE XR_NETSERVER_EXPORTS)
target_link_libraries(xrNetServer PUBLIC s3_gns)

xr_project(xrRazom sync/xrr_voice_capture.cpp)
# A different HELLO tag must be rejected, even if the rest of the handshake matches.
set(tag_file "${CMAKE_CURRENT_LIST_DIR}/build-tag.txt")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${tag_file}")
file(STRINGS "${tag_file}" game_tag)
if(NOT game_tag MATCHES "^-[a-zA-Z0-9._-]+$")
    message(FATAL_ERROR "Invalid Squad3 game tag")
endif()
set_source_files_properties("${engine}/xrGame/xrRazom/net/xrr_net_handshake.cpp"
    PROPERTIES COMPILE_DEFINITIONS "XRR_BUILD_TAG=\"${game_tag}\"")
target_compile_definitions(xrRazom PRIVATE XRGAME_EXPORTS STEAMNETWORKINGSOCKETS_STANDALONELIB)
target_include_directories(xrRazom PRIVATE "${engine}/xrGame" "${engine}/xrServerEntities" "${engine}/xrNetServer"
    "${engine}/xrEngine" "${engine}/3rd party/CxImage" "${engine}/3rd party/opus/include")
target_link_libraries(xrRazom PUBLIC luabind xrCDB xrPhysics xrXMLParser xrParticles s3_gns)


xr_library(xrCPU_Pipe xrCPU_Pipe xrCPU_Pipe.cpp xrSkin2W.cpp PLC.cpp)
target_compile_definitions(xrCPU_Pipe PRIVATE XRCPU_PIPE_EXPORTS=1 R_R1=1 R_R2=2 R_R3=3 R_R4=4)
target_include_directories(xrCPU_Pipe PRIVATE "${engine}/xrEngine")
target_link_libraries(xrCPU_Pipe PUBLIC xrCore xrCDB)

set(lua_ext "${engine}/3rd party/lua-extensions")
set(socket_sources auxiliar.c buffer.c compat.c except.c inet.c io.c luasocket.c mime.c
    options.c select.c tcp.c timeout.c udp.c usocket.c)
list(TRANSFORM socket_sources PREPEND "${lua_ext}/luasocket/")
add_library(lua_extensions STATIC "${lua_ext}/base.cpp" "${lua_ext}/script_additional_libs.cpp"
    "${lua_ext}/luapanda.cpp" "${lua_ext}/lfs.c" "${lua_ext}/lmarshal.c" ${socket_sources})
target_link_libraries(lua_extensions PUBLIC s3_luajit)
target_compile_features(lua_extensions PRIVATE cxx_std_17)
target_compile_definitions(lua_extensions PRIVATE S3_NATIVE)
target_compile_options(lua_extensions PRIVATE -fms-extensions -fdeclspec -Wno-ignored-attributes)

if(BUILD_TESTING)
    add_executable(s3_save_test save_test.cpp)
    target_link_libraries(s3_save_test PRIVATE lua_extensions)
    add_test(NAME save_bytecode COMMAND s3_save_test)
    set_tests_properties(save_bytecode PROPERTIES TIMEOUT 10)
endif()

xr_project(xrSound guids.cpp NotificationClient.cpp OpenALDeviceList.cpp SoundRender_CoreA.cpp SoundRender_TargetA.cpp)
target_compile_definitions(xrSound PRIVATE XRSOUND_EXPORTS)
# Environment metadata only. There is no OpenAL device or library dependency.
target_include_directories(xrSound PRIVATE "${engine}/3rd party/OpenAL-new/include")
pkg_check_modules(VORBISFILE REQUIRED IMPORTED_TARGET vorbisfile)
target_link_libraries(xrSound PUBLIC xrCDB PkgConfig::VORBISFILE)

set(simulation "${engine}/xrGame/xrRazom/server/native")
set(model_sources Animation.cpp FBasicVisual.cpp FHierrarhyVisual.cpp FVisual.cpp FProgressive.cpp
    FSkinned.cpp SkeletonAnimated.cpp SkeletonCustom.cpp SkeletonRigid.cpp SkeletonX.cpp
    ModelPool.cpp light.cpp Light_DB.cpp dxParticleCustom.cpp ParticleEffect.cpp ParticleGroup.cpp ParticleEffectActions.cpp ParticleEffectDef.cpp PSLibrary.cpp)
list(TRANSFORM model_sources PREPEND "${engine}/Layers/xrRender/")
add_library(xrModels STATIC ${model_sources} "${engine}/Layers/xrAPI/xrAPI.cpp" "${simulation}/models/simulation.cpp"
    "${simulation}/models/interfaces.cpp" "${simulation}/models/defaults.cpp")
target_include_directories(xrModels PRIVATE "${simulation}/models" "${engine}/Layers/xrRender"
    "${engine}/xrEngine" "${engine}/xrGame" "${engine}/xrServerEntities")
target_precompile_headers(xrModels PRIVATE "${simulation}/models/stdafx.h")
target_link_libraries(xrModels PUBLIC xrCore xrCDB xrParticles luabind xrPhysics s3_gns)

add_executable(s3_sim "${simulation}/main.cpp" "${simulation}/lua_files.cpp")
# An installation has the network library next to the game.
set_target_properties(s3_sim PROPERTIES BUILD_RPATH "$ORIGIN")
target_include_directories(s3_sim PRIVATE "${engine}/xrEngine" "${engine}/xrServerEntities" "${engine}/xrGame")
target_link_libraries(s3_sim PRIVATE
    "$<LINK_GROUP:RESCAN,xrEngine,xrCPU_Pipe,lua_extensions,xrSound,xrModels,xrGame,xrNetServer,xrRazom,xrPhysics,xrParticles,xrCore,xrXMLParser,xrCDB,luabind,s3_ode>")
