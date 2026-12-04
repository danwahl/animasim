#!/usr/bin/env bash
# Run the AnimaSim deer-crossing OpenSCENARIO in esmini, inside a container (the engine never
# touches the host).
#
#   ./run.sh            # headless (no window) — used in CI, exits 0 when the scenario ends
#   ./run.sh window     # open a viewer window (needs a local X server / $DISPLAY)
#   ./run.sh record     # offscreen render -> platforms/esmini/out/deer_crossing.{mp4,gif,png}
#                       #   no GPU or host X server needed (Xvfb + software GL in-container)
#
# Builds the esmini image (docker/esmini.Dockerfile) on first use and stages every generated
# .osgb the catalog references into ./models/, and their textures into ./textures/. The ego
# car model and the textured road come from esmini's model pack baked into the image (added
# to esmini via --path below).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
IMAGE="animasim/esmini:latest"
OSC="platforms/esmini/scenarios/deer_crossing.xosc"
MODELS="/opt/esmini/models"          # baked demo model pack (car model + road textures)

MODE="${1:-headless}"; shift || true

# 1. Build the esmini image once.
if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    docker build -f "$REPO/docker/esmini.Dockerfile" -t "$IMAGE" "$REPO/docker"
fi

# 2. Stage every .osgb the catalog references, and their textures (run `uv run animasim convert <animal>` first).
if [[ ! -f "$REPO/assets/generated/osgb/deer.osgb" ]]; then
    echo "Missing assets/generated/osgb/deer.osgb — run 'uv run animasim convert deer'." >&2
    exit 1
fi
mkdir -p "$HERE/models" "$HERE/textures"
cp -f "$REPO/assets/generated/osgb/"*.osgb "$HERE/models/"
cp -f "$REPO/assets/generated/textures/"*_detail.png "$HERE/textures/"  # models/ reference ../textures

# 3. Run the scenario in the container (repo mounted at /work).
common=(--rm -v "$REPO:/work" -w /work "$IMAGE"
        esmini --osc "$OSC" --path "$MODELS" --fixed_timestep 0.05)
case "$MODE" in
    headless)
        exec docker run "${common[@]}" --headless "$@"
        ;;
    window)
        exec docker run -e DISPLAY -v /tmp/.X11-unix:/tmp/.X11-unix \
            "${common[@]}" --window 60 60 1200 800 "$@"
        ;;
    record)
        # Offscreen recording without a GPU or host X server: a virtual display (Xvfb) +
        # software GL (llvmpipe), esmini windowed with --capture_screen; ffmpeg -> mp4/gif.
        mkdir -p "$HERE/out"
        exec docker run --rm -v "$REPO:/work" -w /work \
            -e LIBGL_ALWAYS_SOFTWARE=1 -e GALLIUM_DRIVER=llvmpipe \
            -e HOST_UID="$(id -u)" -e HOST_GID="$(id -g)" \
            "$IMAGE" bash -lc '
                set -e
                Xvfb :99 -screen 0 1280x720x24 +extension GLX +render -noreset >/tmp/xvfb.log 2>&1 &
                export DISPLAY=:99; sleep 1.5
                OUT=/work/platforms/esmini/out; FR=$(mktemp -d); cd "$FR"
                esmini --osc "/work/'"$OSC"'" --path "'"$MODELS"'" --fixed_timestep 0.05 \
                       --window 0 0 1280 720 --capture_screen --disable_stdout
                N=$(ls screen_shot_*.tga | wc -l); echo "captured $N frames"
                ffmpeg -loglevel error -y -framerate 20 -i screen_shot_%05d.tga \
                       -vf format=yuv420p -c:v libx264 -movflags +faststart "$OUT/deer_crossing.mp4"
                # the action from the start (approach -> deer crosses -> ALKS brakes -> stop),
                # matching the docs gif spec: 600px, 20fps, 150 frames
                ffmpeg -loglevel error -y -start_number 0 -framerate 20 -i screen_shot_%05d.tga \
                       -frames:v 150 -vf "scale=600:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse" \
                       "$OUT/deer_crossing.gif"
                # lossy-optimize the gif to docs size (keeps dimensions/fps/frames)
                gifsicle -O3 --lossy=30 -b "$OUT/deer_crossing.gif"
                # representative still: ~70% through the run (deer in the lane, ego braking)
                ffmpeg -loglevel error -y -i "screen_shot_$(printf %05d $(( N * 7 / 10 ))).tga" "$OUT/deer_crossing.png"
                chown -R "$HOST_UID:$HOST_GID" "$OUT"
                echo "wrote $OUT/deer_crossing.{mp4,gif,png}"
            '
        ;;
    *)
        echo "usage: $0 [headless|window|record]" >&2; exit 2 ;;
esac
