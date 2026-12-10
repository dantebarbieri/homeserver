# Arnis' Linux release, for generating the Cities worlds headless on the server.
# minecraft-cities/auto-regenerate.sh builds it with the release it resolved:
#
#   docker build -t cities-arnis:local --build-arg ARNIS_VERSION=v3.5.0 \
#       --build-arg ARNIS_SHA256=<digest of arnis-linux.tar.gz> dockerfiles/cities-arnis
#
# The release binary is the Tauri GUI build; with command-line arguments it never opens
# a window, but it still links GTK and WebKit, hence the libraries.
FROM debian:bookworm-slim

ARG ARNIS_VERSION=v3.5.0
ARG ARNIS_SHA256=edbb012789d4aa4b64779b66b4de8f39d357cc29612812f42ee1cf1f31d9a237

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl python3 libwebkit2gtk-4.1-0 libgtk-3-0 \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL -o /tmp/arnis.tar.gz \
        "https://github.com/louis-e/arnis/releases/download/${ARNIS_VERSION}/arnis-linux.tar.gz" \
    && echo "${ARNIS_SHA256}  /tmp/arnis.tar.gz" | sha256sum -c - \
    && tar -xzf /tmp/arnis.tar.gz -C /tmp \
    && install -m 755 "$(find /tmp -maxdepth 2 -type f -name 'arnis-linux' | head -n1)" /usr/local/bin/arnis \
    && rm -rf /tmp/arnis* \
    && arnis --help >/dev/null

LABEL org.opencontainers.image.version="${ARNIS_VERSION}"
