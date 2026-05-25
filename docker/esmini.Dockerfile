# esmini (OpenSCENARIO player) in a container, so the engine never touches the host.
# Fetches a prebuilt esmini release at build time and runs it headless by default.
FROM ubuntu:22.04
ARG ESMINI_VERSION=v3.1.0

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        curl ca-certificates unzip \
        libgl1 libgl1-mesa-dri libglu1-mesa libglib2.0-0 fontconfig libxml2 libgomp1 \
        libx11-6 libxrandr2 libxi6 libxinerama1 libxcursor1 libxext6 \
        libsm6 libice6 libxrender1 libxfixes3 \
        xvfb xauth mesa-utils ffmpeg \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    curl -fsSL "https://github.com/esmini/esmini/releases/download/${ESMINI_VERSION}/esmini-bin_Linux.zip" \
        -o /tmp/esmini.zip; \
    unzip -q /tmp/esmini.zip -d /tmp/esmini-dist; \
    mkdir -p /opt/esmini; \
    cp -r /tmp/esmini-dist/*/. /opt/esmini/ 2>/dev/null || cp -r /tmp/esmini-dist/. /opt/esmini/; \
    rm -rf /tmp/esmini.zip /tmp/esmini-dist; \
    find /opt/esmini -type f -name esmini

ENV PATH=/opt/esmini/bin:$PATH
ENV LD_LIBRARY_PATH=/opt/esmini/bin:/opt/esmini/lib
WORKDIR /work
