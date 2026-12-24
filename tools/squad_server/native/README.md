# CPU and transport builds

Run CMake from the repository root. Keep output outside the checkout. The desktop game continues to use its original Visual Studio solution. The standalone targets do not include R4 or use DirectX.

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

Use `-DS3_BUILD_NETWORK=OFF` for the CPU tests without GNS. The build directory contains private development artifacts. Never publish SDKs, game installations, gameplay logs or personal profiles with a binary.

## Interoperability with the Wine QA world

The [Wine runner](../test/linux/run.py) accepts `--native-load PATH`. Use a separate directory containing only the ELF64 `S3Load` executable, `libGameNetworkingSockets.so` and any missing runtime dependencies reported by `ldd`. The tested Ubuntu build also needed `libprotobuf.so.32` in the Debian Wine container. Reuse the [stopped QA lab and runtime setup](../HEADLESS.md#linux-smoke-test) and choose a new private output directory for each run.

The offline container opens Cordon under Wine and joins with one full Windows game under Wine. Two native Linux protocol clients then join that same map, exchange state and shot events, and drain their connections. The profile comes from the full client's log in the disposable container. The presence of native network peers alone says nothing about whether game logic runs natively.

## Native engine libraries

The optional Linux build uses Clang 18, oneTBB, POSIX threads, glibc and the engine's own virtual file system. For faster compilation on a Windows Docker host, copy the source tree to a private Linux volume first. Keep filenames unchanged. The Clang overlay handles case differences in includes while the game indexes mixed-case files separately at runtime.

```sh
cmake -S /project -B /work/engine -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
  -DCMAKE_PREFIX_PATH=/work/prefix -DS3_BUILD_ENGINE=ON
cmake --build /work/engine -j 5 --target s3_core_test s3_shared_blocks
ctest --test-dir /work/engine -R 'core_native|shared_blocks' --output-on-failure
```

The first test initializes xrCore in a new private directory. It exercises INI loading, mixed-case paths, `.xrignore`, exclusive writes, mapped files and archive offsets, CP1251 conversion, real worker threads, oneTBB and shutdown of the log writer. The second repeatedly acquires shared blocks while another thread cleans them. Neither test starts a map.
