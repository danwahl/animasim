# Tiny image providing OpenSceneGraph's `osgconv` for OBJ -> .osgb conversion
# (the format esmini consumes). The rest of the AnimaSim pipeline is pure Python
# (run via uv): glTF->glb with pygltflib, OBJ copy, metadata. USD is produced by
# the Isaac Sim container's glTF importer (see platforms/isaacsim/).
FROM ubuntu:22.04

RUN apt-get update \
    && apt-get install -y --no-install-recommends openscenegraph \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /work
ENTRYPOINT []
