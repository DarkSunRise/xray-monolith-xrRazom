#!/bin/bash
# An evening of two full clients on the world of an unpacked squad3-server.tar. From the checkout, in that Linux:
#
#   bash ds/tools/squad_server/test/home.sh ~/squad3 6 1         hours, and the number that decides what happens
#   bash ds/tools/squad_server/test/home.sh ~/squad3 6 2 --known the same characters another evening
#
# CPUS=0-7 MEMORY=12g before it gives the world no more than a laptop has.
#
# Not for a world where people play: it puts two test clients and test scripts into it. The maps have to run with
# "server_flags": ["-s3_profile"] in world/world.json. What happened is in FOLDER/world/evening.jsonl and evening/.
set -e
here=$(cd "$1" && pwd) from=$(cd "$(dirname "$0")/.." && pwd) image=squad3-home:local
hours=$2 seed=$3; shift 3
in_image() { docker run --rm --name squad3-players --init --network "$net" -u "$(id -u):$(id -g)" -v "$here:/squad3" "$@"; }
[ -z "$(docker ps -q --filter 'name=^/squad3-world$')" ] || (cd "$here" && ./squad3.sh stop)
for one in test load; do
    rm -rf "$here/ds/tools/squad_server/$one"; cp -r "$from/$one" "$here/ds/tools/squad_server/"
done
rm -rf "$here/ds/tools/xrr_test"; cp -r "$from/../xrr_test" "$here/ds/tools/"
net=none in_image "$image" python3 -B /squad3/ds/tools/squad_server/provision.py /squad3/donor /squad3/world \
    --role online --headless-only --clients 2 | tail -2
rm -f "$here"/world/owner-*.txt
net=host in_image --pid host --shm-size 1g -v squad3-socket:/var/run/postgresql -v /etc/localtime:/etc/localtime:ro \
    "$image" python3 -B -u /squad3/ds/tools/squad_server/test/home.py /squad3/world "$hours" "$seed" "$@" &
players=$!
while kill -0 $players 2>/dev/null; do
    if [ -f "$here/world/owner-request.txt" ]; then
        action=$(cat "$here/world/owner-request.txt"); rm "$here/world/owner-request.txt"
        code=0; (cd "$here" && ./squad3.sh "$action") || code=$?
        [ "$action" != start ] || [ -z "$CPUS" ] || docker update --cpuset-cpus "$CPUS" squad3-world >/dev/null
        [ "$action" != start ] || [ -z "$MEMORY" ] || docker update --memory "$MEMORY" --memory-swap "$MEMORY" squad3-world >/dev/null
        echo $code > "$here/world/owner-answer.new"; mv "$here/world/owner-answer.new" "$here/world/owner-answer.txt"
    fi
    sleep 0.5
done
wait $players
