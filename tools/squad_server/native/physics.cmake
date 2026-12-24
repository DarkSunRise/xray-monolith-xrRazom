# Use the engine's fork, including its joint implementations and dSINGLE ABI.
set(ode_root "${engine}/3rd party/ode")
set(ode_files
    array.cpp Bounder33.cpp collision_kernel.cpp collision_quadtreespace.cpp
    collision_space.cpp collision_std.cpp collision_transform.cpp collision_util.cpp
    error.cpp export-dif.cpp fastdot.c fastldlt.c fastlsolve.c fastltsolve.c joint.cpp
    lcp.cpp mass.cpp mat.cpp matrix.cpp memory.cpp misc.cpp obstack.cpp ode.cpp
    odemath.cpp quickstep.cpp rotation.cpp step.cpp stepfast.cpp StepJointInternal.cpp
    testing.cpp timer.cpp util.cpp)
list(TRANSFORM ode_files PREPEND "${ode_root}/ode/src/")
set_source_files_properties(${ode_files} PROPERTIES LANGUAGE CXX)
add_library(s3_ode STATIC ${ode_files} "${ode_root}/contrib/msvc7/ode_default/de_padf_integration.cpp")
target_include_directories(s3_ode PUBLIC "${ode_root}/include")
target_compile_definitions(s3_ode PUBLIC dSINGLE dNODEBUG)
target_compile_features(s3_ode PUBLIC cxx_std_17)
if(MSVC)
    target_compile_definitions(s3_ode PRIVATE _CRT_SECURE_NO_WARNINGS)
    target_compile_options(s3_ode PRIVATE /Gy)
    target_link_libraries(s3_ode PRIVATE user32)
else()
    target_compile_options(s3_ode PRIVATE "SHELL:-include \"${CMAKE_CURRENT_LIST_DIR}/ode_platform.h\"" -ffunction-sections -fdata-sections)
    target_link_options(s3_ode INTERFACE -Wl,--gc-sections)
endif()
if(BUILD_TESTING)
    add_executable(s3_physics_test physics_test.cpp)
    target_link_libraries(s3_physics_test PRIVATE s3_ode)
    add_test(NAME native.physics COMMAND s3_physics_test)
endif()
