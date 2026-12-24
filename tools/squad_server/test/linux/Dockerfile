# Build from stdin. No engine, SDK, QA saves or game data in the image.
FROM debian:trixie-slim
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    wine64 wine python3 locales fonts-dejavu-core xvfb xauth \
    && localedef -i ru_RU -f UTF-8 ru_RU.UTF-8 \
    && useradd --create-home --uid 10001 tester \
    && apt-get clean
USER tester
WORKDIR /home/tester
ENV LANG=ru_RU.UTF-8 WINEARCH=win64 WINEDEBUG=fixme-all WINEDLLOVERRIDES="mscoree,mshtml="
