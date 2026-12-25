# Native Linux server, headless client and cross-platform tests

Run CMake from the repository root. Keep output outside the checkout. The desktop game continues to use its original Visual Studio solution. The standalone targets do not include R4 or use DirectX.

* `s3_sim` is an optional Linux x86-64 AVX executable. It runs the game with `-s3_server` or `-s3_headless` and reuses the xrRazom protocol, gameplay, physics and script code. The Steam desktop backend and R4 renderer are excluded.
* `s3_frames_test` removes an active listener during frame dispatch. It reproduces a Linux failure caused by comparing signed priority −1 with a 64-bit `unsigned long` mask.
* `s3_ode` is the engine's bundled, single-precision physics library. `s3_physics_test` advances a falling body with QuickStep, then checks two sphere/plane collision queries.
* `S3Load` runs network peers without the game. It uses the same workload, packet codec, content fingerprints, lease verification and graceful disconnect checks on both systems. It requires a stopped or running local QA installation appropriate for the selected mode. Launch the workload from that installation's server bin directory.
* `s3_transport_test` connects a pair of GameNetworkingSockets endpoints on the local machine and sends synthetic player states. It needs no game data, account or Steam client.

## Windows

From an x64 Visual Studio developer shell with the project's Windows GNS headers, import library and DLL already installed:

```powershell
cmake -S . -B ../build/native-windows -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build ../build/native-windows --parallel
ctest --test-dir ../build/native-windows -V
```

## Linux x86-64

The [Dockerfile](Dockerfile) installs a build environment only. Pass it to Docker on stdin to avoid sending game data as build context. These commands use a writable Linux working directory and a read-only source tree.

```sh
docker build -t squad3-native:dev - < tools/squad_server/native/Dockerfile
mkdir -p ../build/native-linux
docker run --rm -it -u "$(id -u):$(id -g)" -e HOME=/work \
  -v "$PWD:/project:ro" -v "$(realpath ../build/native-linux):/work" squad3-native:dev bash
```

Inside the container, build the public [standalone GNS library](https://github.com/ValveSoftware/GameNetworkingSockets) providing the V12 interface. The commit below is the one tested. No Steamworks SDK is needed for this path.

```sh
git init gns
git -C gns fetch --depth 1 https://github.com/ValveSoftware/GameNetworkingSockets.git 27706bd740db333167f4c6b7f7bf7723479f8aaa
git -C gns checkout --detach FETCH_HEAD
cmake -S gns -B gns-out -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX=/work/prefix -DENABLE_ICE=OFF -DBUILD_SHARED_LIB=ON \
  -DBUILD_STATIC_LIB=OFF -DBUILD_TESTS=OFF -DBUILD_EXAMPLES=OFF -DBUILD_TOOLS=OFF
cmake --build gns-out -j4 && cmake --install gns-out
cmake -S /project -B out -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH=/work/prefix
cmake --build out -j4 && ctest --test-dir out -V
```

Use `-DS3_BUILD_NETWORK=OFF` with the engine disabled for the CPU tests without GNS. The game itself always requires GNS. The build directory contains private development artifacts. Never publish SDKs, game installations, gameplay logs or personal profiles with a binary.

## Interoperability with the Wine QA world

The [Wine runner](../test/linux/run.py) accepts `--native-load PATH`. Use a separate directory containing only the ELF64 `S3Load` executable, `libGameNetworkingSockets.so` and any missing runtime dependencies reported by `ldd`. The tested Ubuntu build also needed `libprotobuf.so.32` in the Debian Wine container. Reuse the [stopped QA lab and runtime setup](../HEADLESS.md#linux-smoke-test) and choose a new private output directory for each run.

The offline container opens Cordon under Wine and joins with one full Windows game under Wine. Two native Linux protocol clients then join that same map, exchange state and shot events, and drain their connections. The profile comes from the full client's log in the disposable container. The presence of native network peers alone says nothing about whether game logic runs natively.

## Native engine libraries

The optional Linux build uses Clang 18, oneTBB, POSIX threads, glibc and the engine's own virtual file system. For faster compilation on a Windows Docker host, copy the source tree to a private Linux volume first. Keep filenames unchanged. The Clang overlay handles case differences in includes while the game indexes mixed-case files separately at runtime.

```sh
cmake -S /project -B /work/engine -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
  -DCMAKE_PREFIX_PATH=/work/prefix -DS3_BUILD_ENGINE=ON
cmake --build /work/engine -j 5
ctest --test-dir /work/engine --output-on-failure
mkdir -p /work/portable
cp /work/engine/tools/squad_server/native/{s3_sim,S3Load} /work/portable/
cp -L /work/prefix/lib/libGameNetworkingSockets.so /work/portable/
LD_LIBRARY_PATH=/work/portable ldd /work/portable/s3_sim
```

`core_native` initializes xrCore in a temporary directory, tests mapped archive offsets, mixed-case paths, CP1251 conversion, threading and log shutdown. `shared_blocks` exercises concurrent cleanup. `simulation_native` runs a real collision query through Lua and luabind and advances an ODE body. `save_bytecode` checks a small function dumped by Windows LuaJIT. The game builds the bundled LuaJIT in the build tree. Distribution LuaJIT may use a different bytecode format for functions persisted in GAMMA saves.

## The whole world

[lab.py](../test/linux/lab.py) does the above in volumes of Docker and then runs the ordinary coordinator with PostgreSQL and full clients, as [on Windows](../ONLINE.md#checks). A repeated `build` compiles only what changed.

```powershell
python -B tools/squad_server/test/linux/lab.py build
python -B tools/squad_server/test/linux/lab.py install E:/path/to/packed-donor
python -B tools/squad_server/test/linux/lab.py checks
python -B tools/squad_server/test/linux/lab.py online
```

`s3_lua` is the bundled LuaJIT as a program, for [lua_check.py](../lua_check.py).

## Offline game tests

The runtime image contains system libraries, Python and PostgreSQL. Build it by passing the Dockerfile alone on stdin. The native executable, GNS and existing game content are staged separately for each run. The two Linux roles share [the same protocol tag](build-tag.txt) with the Windows build. The handshake rejects mismatched tags.

Run these commands from the parent of the engine checkout. The paths assume the build volume above is `build/native-linux`. Choose a new output directory for each run. The donor must be a stopped, compact loopback QA world with pristine saves. Never point it at a live install.

```powershell
Get-Content -Raw ds/tools/squad_server/test/linux/Dockerfile.native | docker build -t squad3-qa-native:local -
python -B -u ds/tools/squad_server/test/linux/run.py build/lab-headfinal build/linux-game-01 --native-engine build/native-linux/portable --local-data --round-trip --restart
```

The main run uses only ELF64 game processes. Add `--native-load build/native-linux/portable` to connect two additional network-only clients. To test a real Windows DX11 peer instead, run on the Windows host with a complete, stopped `peer1` QA installation named `SquadQA1` and the current Windows executable.

```powershell
python -B -u ds/tools/squad_server/test/linux/run.py build/lab-headfinal build/linux-win-01 --native-engine build/native-linux/portable --local-data --windows-client build/lab-online/peer1 --round-trip --restart
```

The Windows process renders with a hidden window. The [bridge](../test/linux/bridge.py) transports UDP datagrams between the two loopbacks over `docker exec -i`. The container runs with `--network none` and exposes no TCP or UDP port to the LAN. Do not use bridge latency to estimate a real network. The QA client reads and updates its own test profile. The Linux container never receives the Windows profile or binary.

In both runs the driver verifies map ownership in an ephemeral database, cash, inventory, wear, health, ammunition, a saved marker, a clean disconnect and restore. Linux PSS is sampled from `/proc` for Linux game processes only. Treat the results directory as private. It contains gameplay logs and may contain local identifiers.
