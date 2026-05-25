#!/usr/bin/env bash
# Run the deer-crossing OpenSCENARIO in esmini, inside a container (the engine never
# touches the host).
#
#   ./run.sh            # headless (no window) — used in CI, exits 0 when the scenario ends
#   ./run.sh window     # open a viewer window (needs a local X server / $DISPLAY)
#   ./run.sh record     # offscreen render -> platforms/esmini/out/deer_crossing.{mp4,gif}
#                       #   no GPU or host X server needed (Xvfb + software GL in-container)
#
# Builds the esmini image (docker/esmini.Dockerfile) on first use and stages the
# generated deer.osgb where the catalog expects it (./models/deer.osgb).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
IMAGE="animasim/esmini:latest"
OSC="platforms/esmini/scenarios/deer_crossing.xosc"

MODE="${1:-headless}"; shift || true

# 1. Build the esmini image once.
if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    docker build -f "$REPO/docker/esmini.Dockerfile" -t "$IMAGE" "$REPO/docker"
fi

# 2. Stage the deer model (run `uv run animasim convert deer` first to generate it).
if [[ ! -f "$REPO/assets/generated/deer/deer.osgb" ]]; then
    echo "Missing assets/generated/deer/deer.osgb — run 'uv run animasim convert deer'." >&2
    exit 1
fi
mkdir -p "$HERE/models"
cp -f "$REPO/assets/generated/deer/deer.osgb" "$HERE/models/deer.osgb"

# 3. Run the scenario in the container (repo mounted at /work).
common=(--rm -v "$REPO:/work" -w /work "$IMAGE"
        esmini --osc "$OSC" --fixed_timestep 0.05)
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
                esmini --osc "/work/'"$OSC"'" --fixed_timestep 0.05 \
                       --window 0 0 1280 720 --capture_screen --disable_stdout
                echo "captured $(ls screen_shot_*.tga | wc -l) frames"
                ffmpeg -loglevel error -y -framerate 20 -i screen_shot_%05d.tga \
                       -vf format=yuv420p -c:v libx264 -movflags +faststart "$OUT/deer_crossing.mp4"
                ffmpeg -loglevel error -y -start_number 100 -framerate 20 -i screen_shot_%05d.tga \
                       -frames:v 150 -vf "scale=600:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse" \
                       "$OUT/deer_crossing.gif"
                # representative still: deer entering the road as the car bears down (~t=7.5s)
                ffmpeg -loglevel error -y -i screen_shot_00150.tga "$OUT/deer_crossing.png"
                chown -R "$HOST_UID:$HOST_GID" "$OUT"
                echo "wrote $OUT/deer_crossing.{mp4,gif}"
            '
        ;;
    *)
        echo "usage: $0 [headless|window|record]" >&2; exit 2 ;;
esac
