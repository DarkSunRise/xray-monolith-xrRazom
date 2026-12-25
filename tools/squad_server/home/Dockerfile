# The engine's libraries, Python and PostgreSQL for a world on a computer of its own, see squad3.sh.
# The database and the world run from it as two containers. No game files get in here.
FROM postgres:17-trixie
RUN apt-get update && apt-get install -y --no-install-recommends python3 libtbb12 libvorbisfile3 libprotobuf32t64 \
        libssl3t64 && rm -rf /var/lib/apt/lists/*
