if(NOT CMAKE_SIZEOF_VOID_P EQUAL 8 OR NOT CMAKE_SYSTEM_PROCESSOR MATCHES "^(AMD64|amd64|x86_64|X86_64)$")
    message(FATAL_ERROR "The current game and protocol target x86-64.")
endif()

set(engine "${PROJECT_SOURCE_DIR}/src")
include(physics.cmake)
if(BUILD_TESTING)
    add_executable(s3_frames_test frames_test.cpp)
    target_compile_features(s3_frames_test PRIVATE cxx_std_17)
    target_include_directories(s3_frames_test PRIVATE "${engine}")
    add_test(NAME native.frame_dispatch COMMAND s3_frames_test)
endif()
option(S3_BUILD_ENGINE "Build the native Linux server and headless client" OFF)
option(S3_BUILD_NETWORK "Build the standalone GameNetworkingSockets workload" ON)
if(NOT S3_BUILD_NETWORK AND NOT S3_BUILD_ENGINE)
    return()
endif()
set(load "${CMAKE_CURRENT_SOURCE_DIR}/../load")
if(WIN32 AND EXISTS "${PROJECT_SOURCE_DIR}/3rd party/GNS/include/steam/isteamnetworkingsockets.h"
         AND EXISTS "${PROJECT_SOURCE_DIR}/3rd party/GNS/lib/x64/GameNetworkingSockets.lib"
         AND EXISTS "${PROJECT_SOURCE_DIR}/xrRazom/bin/GameNetworkingSockets.dll")
    add_library(s3_gns SHARED IMPORTED)
    set_target_properties(s3_gns PROPERTIES
        IMPORTED_IMPLIB "${PROJECT_SOURCE_DIR}/3rd party/GNS/lib/x64/GameNetworkingSockets.lib"
        IMPORTED_LOCATION "${PROJECT_SOURCE_DIR}/xrRazom/bin/GameNetworkingSockets.dll"
        INTERFACE_INCLUDE_DIRECTORIES "${PROJECT_SOURCE_DIR}/3rd party/GNS/include")
else()
    find_package(GameNetworkingSockets CONFIG REQUIRED)
    add_library(s3_gns ALIAS GameNetworkingSockets::GameNetworkingSockets)
endif()

if(S3_BUILD_ENGINE)
    include(engine.cmake)
endif()
if(NOT S3_BUILD_NETWORK)
    return()
endif()

function(s3_network_program name)
    add_executable(${name} ${ARGN})
    target_compile_features(${name} PRIVATE cxx_std_20)
    target_include_directories(${name} PRIVATE "${load}")
    target_link_libraries(${name} PRIVATE s3_gns Threads::Threads)
    if(MSVC)
        target_compile_options(${name} PRIVATE /utf-8 /EHsc)
    endif()
    if(WIN32)
        add_custom_command(TARGET ${name} POST_BUILD
            COMMAND "${CMAKE_COMMAND}" -E copy_if_different "$<TARGET_FILE:s3_gns>" "$<TARGET_FILE_DIR:${name}>"
            VERBATIM)
    endif()
endfunction()

s3_network_program(S3Load "${load}/load.cpp" "${load}/state.cpp" "${load}/join.cpp")
if(BUILD_TESTING)
    s3_network_program(s3_transport_test transport_test.cpp "${load}/state.cpp")
    add_test(NAME native.gns_state COMMAND s3_transport_test)
    set_tests_properties(native.gns_state PROPERTIES TIMEOUT 15)
endif()
