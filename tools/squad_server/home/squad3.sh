#!/bin/bash
# Squad3 world on a Linux computer. It needs an x86-64 CPU with AVX, Docker, and nothing else.
#
#   ./squad3.sh start     prepares what is missing, then runs the world, also after every start of the computer
#   ./squad3.sh stop      saves everything and stops, also for the next start of the computer
#   ./squad3.sh status    which maps run, and who plays
#   ./squad3.sh log       what the world says, Ctrl+C ends it
#   ./squad3.sh say TEXT  a message to every player
#   ./squad3.sh update FILE   a new version from ship.py --update. Characters and maps stay
#
# Its folder holds everything: ds and build (the server), donor (the game), world (settings, maps, backups of the
# characters). The characters themselves are in the volume squad3-characters of Docker.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
here=$PWD image=squad3-home:local tools=ds/tools/squad_server
docker=(docker); docker info >/dev/null 2>&1 || docker=(sudo docker)
fail() { echo "$*" >&2; exit 1; }
runs() { [ -n "$("${docker[@]}" ps -q --filter "name=^/$1\$")" ]; }

check() {
    grep -qw avx /proc/cpuinfo || fail "This processor has no AVX, the server cannot run on it."
    command -v docker >/dev/null || fail "Install Docker first. On Ubuntu, Debian and Mint: sudo apt install docker.io"
    "${docker[@]}" info >/dev/null || fail "Docker does not answer. Try: sudo systemctl enable --now docker"
    [ -d donor ] && [ -d ds ] && [ -f build/native-linux/portable/s3_sim ] || fail "Files are missing. Unpack squad3-server.tar again."
}

prepare() {
    if ! cmp -s version world/version || ! "${docker[@]}" image inspect "$image" >/dev/null 2>&1; then
        echo "Preparing the libraries"
        "${docker[@]}" build -q -t "$image" - < "$tools/home/Dockerfile" >/dev/null
    fi
    if [ ! -f world/world.json ]; then
        mkdir -p world
        # A map takes about 1.3 GiB. Leave some for the system and the database.
        local ram maps
        ram=$(awk '/MemTotal/ {print int($2 / 1048576)}' /proc/meminfo)
        maps=$(( (ram - 4) * 10 / 13 ))
        [ "$maps" -lt 3 ] && echo "Only $ram GiB of memory: three maps may run together, and that is tight." && maps=3
        [ "$maps" -gt 12 ] && maps=12
        sed "s/\"maps_at_once\": [0-9]*/\"maps_at_once\": $maps/" world.json > world/world.json
        echo "$ram GiB of memory, so up to $maps maps run together. That is maps_at_once in world/world.json."
    fi
    # Again after every update: it puts the current build into each map and keeps their worlds.
    if ! cmp -s version world/version; then
        echo "Putting the build into the maps"
        "${docker[@]}" run --rm --network none -u "$(id -u):$(id -g)" -v "$here:/squad3" "$image" \
            python3 -B "/squad3/$tools/provision.py" /squad3/donor /squad3/world --role online --headless-only | tail -1
        cp version world/version
    fi
}

start() {
    check
    runs squad3-world && fail "The world runs already."
    prepare
    "${docker[@]}" rm -f squad3-world squad3-database >/dev/null 2>&1 || true
    # The database has no network. The world reaches it through a folder that the two share.
    "${docker[@]}" run -d --name squad3-database --restart unless-stopped --network none --memory 1g \
        -v squad3-characters:/var/lib/postgresql/data -v squad3-socket:/var/run/postgresql \
        -e POSTGRES_PASSWORD="$(head -c 24 /dev/urandom | base64)" "$image" postgres -c listen_addresses= >/dev/null
    # Players talk to it, so it is no administrator, and gets neither Docker nor any other folder.
    "${docker[@]}" run -d --name squad3-world --init --restart unless-stopped --stop-timeout 300 --network host \
        --ulimit nofile=65536 --cap-drop ALL --security-opt no-new-privileges -u "$(id -u):$(id -g)" \
        -v "$here:/squad3" -v squad3-socket:/var/run/postgresql -v /etc/localtime:/etc/localtime:ro \
        "$image" sh "/squad3/$tools/home/world.sh" >/dev/null
    echo "The world starts. The first time it makes every map, a quarter of an hour or more. Look with: ./squad3.sh log"
    if command -v ufw >/dev/null && systemctl is-active -q ufw; then
        echo "This computer has a firewall. If friends do not get in: sudo ufw allow 28780:28816/udp"
    fi
}

stop() {
    runs squad3-world || fail "The world does not run."
    echo "Saving"
    "${docker[@]}" stop -t 300 squad3-world >/dev/null
    "${docker[@]}" stop -t 60 squad3-database >/dev/null
    tail -1 world/world.log
}

ask() { "${docker[@]}" exec squad3-world python3 -B "/squad3/$tools/online.py" "$1" /squad3/world "${@:2}"; }

case ${1:-} in
    start) start ;;
    stop) stop ;;
    status) runs squad3-world || fail "The world does not run."; ask status ;;
    log) tail -n 40 -F world/world.log ;;
    say) [ -n "${2:-}" ] || fail "Say what?"; ask say "$2" ;;
    update)
        [ -f "${2:-}" ] || fail "Name the file: ./squad3.sh update squad3-update.tar"
        file=$(readlink -f "$2")
        tar -tf "$file" squad3/version squad3/build/native-linux/portable/s3_sim squad3/donor/gamedata/scripts >/dev/null 2>&1 || fail "$2 is not whole. Copy it again."
        if runs squad3-world; then stop; fi
        rm -rf ds build donor/gamedata/configs donor/gamedata/scripts
        tar -xf "$file" --strip-components=1
        exec ./squad3.sh start ;;
    *) sed -n '2,14s/^# \{0,1\}//p' squad3.sh ;;
esac
