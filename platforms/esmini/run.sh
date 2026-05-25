#!/usr/bin/env bash
# Run the deer-crossing OpenSCENARIO in esmini, inside a container (the engine never
# touches the host).
#
#   ./run.sh            # headless (no window) — used in CI, exits 0 when the scenario ends
#   ./run.sh window     # open a viewer window (needs a local X server / $DISPLAY)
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
    *)
        echo "usage: $0 [headless|window]" >&2; exit 2 ;;
esac
