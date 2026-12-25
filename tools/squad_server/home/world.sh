#!/bin/sh
# Inside the container of the world. The maps outlive a coordinator that has crashed, and the next one finds them.
child=
trap '[ -n "$child" ] && kill -TERM "$child"' TERM INT
while :; do
    python3 -B -u /squad3/ds/tools/squad_server/online.py run /squad3/world &
    child=$!
    wait "$child"; code=$?
    while kill -0 "$child" 2>/dev/null; do wait "$child"; code=$?; done  # a signal ends a wait early
    [ "$code" = 0 ] && exit 0
    echo "The coordinator ended with $code and starts again"
    sleep 5
done
