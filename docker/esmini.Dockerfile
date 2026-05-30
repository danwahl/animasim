# esmini (OpenSCENARIO player) in a container, so the engine never touches the host.
# Fetches a prebuilt esmini release at build time and runs it headless by default.
FROM ubuntu:22.04
ARG ESMINI_VERSION=v3.1.0

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        curl ca-certificates unzip p7zip-full \
        libgl1 libgl1-mesa-dri libglu1-mesa libglib2.0-0 fontconfig libxml2 libgomp1 \
        libx11-6 libxrandr2 libxi6 libxinerama1 libxcursor1 libxext6 \
        libsm6 libice6 libxrender1 libxfixes3 \
        xvfb xauth mesa-utils ffmpeg gifsicle \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    curl -fsSL "https://github.com/esmini/esmini/releases/download/${ESMINI_VERSION}/esmini-bin_Linux.zip" \
        -o /tmp/esmini.zip; \
    unzip -q /tmp/esmini.zip -d /tmp/esmini-dist; \
    mkdir -p /opt/esmini; \
    cp -r /tmp/esmini-dist/*/. /opt/esmini/ 2>/dev/null || cp -r /tmp/esmini-dist/. /opt/esmini/; \
    rm -rf /tmp/esmini.zip /tmp/esmini-dist; \
    find /opt/esmini -type f -name esmini

# esmini's demo model pack (vehicle models + road textures), so scenarios render with the real
# car model and a textured road instead of plain boxes. Fetched at build time from esmini's own
# model-pack URL; not redistributed in this repo.
RUN set -eux; \
    curl -fsSL "https://www.dropbox.com/scl/fi/3jwz3ie6xkgpga33cbyju/models_with_lights.7z?rlkey=9obptnofidldoagn4154iyntl&dl=1" \
        -o /tmp/models.7z \
    || curl -fsSL "https://esmini.asuscomm.com/AICLOUD779364751/models/models.7z" -o /tmp/models.7z; \
    7z x -y -o/opt/esmini /tmp/models.7z >/dev/null; \
    rm -f /tmp/models.7z; \
    test -f /opt/esmini/models/car_white.osgb

ENV PATH=/opt/esmini/bin:$PATH
ENV LD_LIBRARY_PATH=/opt/esmini/bin:/opt/esmini/lib
WORKDIR /work
