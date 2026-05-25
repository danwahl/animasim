#!/usr/bin/env bash
# Run AnimaSim Isaac Sim scripts inside NVIDIA's Isaac Sim container (GPU).
#
#   ./run.sh convert        # deer.glb -> deer.usd (preserves all animation clips)
#   ./run.sh spawn          # spawn the deer USD on a ground plane (headless; screenshot)
#   ./run.sh pilot          # play a clip and drive the deer along a path
#
# Append --windowed to spawn/pilot for an interactive session (needs display/livestream).
#
# Image: NVIDIA's Isaac Sim container from NGC. Pull it once (free NGC account, accept the
# Isaac Sim license), then this script just runs it:
#
#   docker pull nvcr.io/nvidia/isaac-sim:6.0.0-dev2
#
# Any recent isaac-sim tag works; override with ISAAC_IMAGE=<repo:tag>. We don't ship a
# Dockerfile because the base is NVIDIA's licensed image — pull it directly from NGC.
# First launch is slow (Isaac compiles shaders); caches persist in named volumes below.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
IMAGE="${ISAAC_IMAGE:-nvcr.io/nvidia/isaac-sim:6.0.0-dev2}"
GLB="/work/assets/generated/deer/deer.glb"
USD="/work/assets/generated/usd/animals/deer/deer.usd"

run_py() {
    # Persist Isaac's shader/asset caches across runs so only the first launch is slow.
    docker run --rm --gpus all \
        -e ACCEPT_EULA=Y -e PRIVACY_CONSENT=Y -e OMNI_KIT_ALLOW_ROOT=1 \
        -v animasim-isaac-ovcache:/root/.cache/ov \
        -v animasim-isaac-glcache:/root/.cache/nvidia/GLCache \
        -v animasim-isaac-computecache:/root/.nv/ComputeCache \
        -v animasim-isaac-kitcache:/isaac-sim/kit/cache \
        -v "$REPO:/work" -w /work "$IMAGE" /isaac-sim/python.sh "$@"
}

cmd="${1:-}"; shift || true
case "$cmd" in
    convert) run_py /work/platforms/isaacsim/convert_glb_to_usd.py "$GLB" "$USD" ;;
    spawn)   run_py /work/platforms/isaacsim/spawn_deer.py "$@" ;;
    pilot)   run_py /work/platforms/isaacsim/pilot_deer.py "$@" ;;
    *)       echo "usage: $0 {convert|spawn|pilot} [args]" >&2; exit 2 ;;
esac
