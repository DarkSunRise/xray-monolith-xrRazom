# Toolchain only. Keep the game installation, SDKs and saves out of the image.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates build-essential clang cmake ninja-build pkg-config git python3 \
    libprotobuf-dev protobuf-compiler libssl-dev libtbb-dev libluajit-5.1-dev \
    liblzo2-dev libopus-dev zlib1g-dev libogg-dev libvorbis-dev libjpeg-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /work
