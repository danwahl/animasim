#!/usr/bin/env bash
# Run AnimaSim Isaac Sim scripts inside the IsaacLab container (GPU).
#
#   ./run.sh convert        # deer.glb -> deer.usd (preserves all animation clips)
#   ./run.sh spawn          # spawn the deer USD on a ground plane (headless; screenshot)
#   ./run.sh pilot          # play a clip and drive the deer along a path
#
# Append --windowed to spawn/pilot for an interactive session (needs display/livestream).
# Requires the isaac-lab-base image and an NVIDIA GPU. First launch is slow (shader compile).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
IMAGE="${ISAAC_IMAGE:-isaac-lab-base:latest}"
GLB="/work/assets/generated/deer/deer.glb"
USD="/work/assets/generated/usd/animals/deer/deer.usd"

_docker() {
    docker run --rm --gpus all \
        -e ACCEPT_EULA=Y -e PRIVACY_CONSENT=Y -e OMNI_KIT_ALLOW_ROOT=1 \
        -v "$REPO:/work" -w /work "$IMAGE" "$@"
}
run_py() {  _docker /isaac-sim/python.sh "$@"; }                  # lightweight Isaac app
run_lab() { _docker /workspace/isaaclab/isaaclab.sh -p "$@"; }   # IsaacLab launcher

cmd="${1:-}"; shift || true
case "$cmd" in
    convert)
        run_py /work/platforms/isaacsim/convert_glb_to_usd.py "$GLB" "$USD" ;;
    spawn)
        run_lab /work/platforms/isaacsim/spawn_deer.py "$@" ;;
    pilot)
        run_lab /work/platforms/isaacsim/pilot_deer.py "$@" ;;
    *)
        echo "usage: $0 {convert|spawn|pilot} [args]" >&2; exit 2 ;;
esac
