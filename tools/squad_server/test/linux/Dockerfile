# Build from stdin. No engine, SDK, QA saves or game data in the image.
FROM debian:trixie-slim
ARG WITH_XVFB=0
RUN --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    export DEBIAN_FRONTEND=noninteractive && apt-get update \
    && apt-get install -y --no-install-recommends wine64 python3 locales \
    && if [ "$WITH_XVFB" = "1" ]; then apt-get install -y --no-install-recommends xvfb xauth fonts-dejavu-core; fi \
    && localedef -i ru_RU -f UTF-8 ru_RU.UTF-8 \
    && useradd --create-home --uid 10001 tester \
    && apt-get clean
USER tester
WORKDIR /home/tester
ENV LANG=ru_RU.UTF-8 WINEARCH=win64 WINEDEBUG=fixme-all WINEDLLOVERRIDES="mscoree,mshtml="
