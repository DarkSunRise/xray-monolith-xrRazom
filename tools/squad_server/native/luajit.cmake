# GAMMA persists dumped Lua functions in .scoc. Use the same bytecode format
# as Windows. Generate the ELF VM and every target header in the build tree
# so a Windows build and a Linux build can share a checkout.
enable_language(ASM)
set(lua_root "${engine}/3rd party/luajit-2")
set(lua_vm "${CMAKE_CURRENT_BINARY_DIR}/luajit")
file(GLOB inputs CONFIGURE_DEPENDS RELATIVE "${lua_root}/src"
    "${lua_root}/src/*.h" "${lua_root}/src/*.hpp" "${lua_root}/src/lj_*.c"
    "${lua_root}/src/lib_*.c" "${lua_root}/src/host/*.h" "${lua_root}/src/host/*.c")
list(REMOVE_ITEM inputs host/buildvm_arch.h lj_bcdef.h lj_ffdef.h lj_libdef.h lj_recdef.h lj_folddef.h)
foreach(input IN LISTS inputs)
    # buildvm_lib matches "#if LJ_52" and similar lines including the LF.
    configure_file("${lua_root}/src/${input}" "${lua_vm}/${input}" @ONLY NEWLINE_STYLE UNIX)
endforeach()

add_executable(s3_minilua "${lua_vm}/host/minilua.c")
target_link_libraries(s3_minilua PRIVATE m)
set(dasm "${lua_root}/dynasm")
add_custom_command(OUTPUT "${lua_vm}/host/buildvm_arch.h"
    COMMAND s3_minilua "${dasm}/dynasm.lua" -LN -D P64 -D JIT -D FFI
        -o "${lua_vm}/host/buildvm_arch.h" "${lua_root}/src/vm_x86.dasc"
    DEPENDS s3_minilua "${lua_root}/src/vm_x86.dasc" "${dasm}/dynasm.lua"
        "${dasm}/dasm_x86.lua" "${dasm}/dasm_x64.lua" VERBATIM)
set(buildvm_files host/buildvm_arch.h host/buildvm.c host/buildvm_asm.c host/buildvm_fold.c
    host/buildvm_lib.c host/buildvm_peobj.c)
list(TRANSFORM buildvm_files PREPEND "${lua_vm}/")
add_executable(s3_buildvm ${buildvm_files})
target_include_directories(s3_buildvm PRIVATE "${lua_vm}" "${dasm}")
target_link_libraries(s3_buildvm PRIVATE m)

set(lua_libs lib_base.c lib_math.c lib_bit.c lib_string.c lib_table.c lib_io.c
    lib_os.c lib_package.c lib_debug.c lib_jit.c lib_ffi.c)
list(TRANSFORM lua_libs PREPEND "${lua_vm}/")
set(lua_gen lj_vm.s lj_bcdef.h lj_ffdef.h lj_libdef.h lj_recdef.h lj_folddef.h)
list(TRANSFORM lua_gen PREPEND "${lua_vm}/")
add_custom_command(OUTPUT ${lua_gen}
    COMMAND s3_buildvm -m elfasm -o lj_vm.s
    COMMAND s3_buildvm -m bcdef -o lj_bcdef.h ${lua_libs}
    COMMAND s3_buildvm -m ffdef -o lj_ffdef.h ${lua_libs}
    COMMAND s3_buildvm -m libdef -o lj_libdef.h ${lua_libs}
    COMMAND s3_buildvm -m recdef -o lj_recdef.h ${lua_libs}
    COMMAND s3_buildvm -m folddef -o lj_folddef.h lj_opt_fold.c
    DEPENDS s3_buildvm ${lua_libs} "${lua_vm}/lj_opt_fold.c"
    WORKING_DIRECTORY "${lua_vm}" VERBATIM)
list(FILTER inputs INCLUDE REGEX "^lj_.*[.]c$")
list(TRANSFORM inputs PREPEND "${lua_vm}/")
add_library(s3_luajit STATIC ${lua_gen} ${inputs} ${lua_libs} "${lua_vm}/lib_aux.c" "${lua_vm}/lib_init.c")
target_compile_options(s3_luajit PRIVATE $<$<COMPILE_LANGUAGE:C>:-fno-strict-aliasing;-funwind-tables>)
target_include_directories(s3_luajit PUBLIC "${lua_vm}")
target_link_libraries(s3_luajit PUBLIC m ${CMAKE_DL_LIBS})
# For lua_check.py
add_executable(s3_lua "${lua_root}/src/luajit.c")
target_link_libraries(s3_lua PRIVATE s3_luajit)
target_link_options(s3_lua PRIVATE -rdynamic)
if (BUILD_TESTING)
    add_test(NAME lua_upvalue COMMAND s3_lua "${CMAKE_CURRENT_LIST_DIR}/upvalue_test.lua")
endif()
