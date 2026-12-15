#!/usr/bin/env bash
# Run AnimaSim Isaac Sim scripts inside NVIDIA's Isaac Sim container (GPU).
#
#   ./run.sh convert [animal]   # out/flat/<animal>.glb -> <animal>.usd (all clips) + shading variants; default deer
#   ./run.sh spawn              # spawn the deer USD on a ground plane (headless; screenshot)
#   ./run.sh pilot              # play a clip and drive the deer along a path
#   ./run.sh menagerie          # all 12 animals walking together
#   ./run.sh calibrate [animal ...]  # the injury calibration cases in PhysX (all animals by default)
#
# Append --windowed to spawn/pilot/menagerie for an interactive session (needs display/livestream).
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

run_py() {
    # Run the script through python.sh as root (the image's default entrypoint/user won't run
    # a passed script or write the mounted repo); outputs are chowned back to the host user.
    # Named cache volumes keep only the first launch slow.
    docker run --rm --gpus all \
        --entrypoint bash --user root \
        -e ACCEPT_EULA=Y -e PRIVACY_CONSENT=Y -e OMNI_KIT_ALLOW_ROOT=1 \
        -e HOST_UID="$(id -u)" -e HOST_GID="$(id -g)" \
        -v animasim-isaac-ovcache:/root/.cache/ov \
        -v animasim-isaac-glcache:/root/.cache/nvidia/GLCache \
        -v animasim-isaac-computecache:/root/.nv/ComputeCache \
        -v animasim-isaac-kitcache:/isaac-sim/kit/cache \
        -v "$REPO:/work" -w /work "$IMAGE" \
        -c 'set -e
            /isaac-sim/python.sh "$@"
            chown -R "$HOST_UID:$HOST_GID" \
                /work/assets/generated /work/platforms/isaacsim/out 2>/dev/null || true' \
        bash "$@"
}

cmd="${1:-}"; shift || true
case "$cmd" in
    convert)
        animal="${1:-deer}"
        if [ ! -f "$HERE/out/flat/${animal}.glb" ]; then
            echo "missing out/flat/${animal}.glb: run \`animasim convert ${animal}\` first" >&2
            exit 1
        fi
        run_py /work/platforms/isaacsim/convert_glb_to_usd.py \
            "/work/platforms/isaacsim/out/flat/${animal}.glb" \
            "/work/assets/generated/usd/animals/${animal}/${animal}.usd"
        (cd "$REPO" && uv run --extra pipeline animasim shade "$animal")
        ;;
    spawn)   run_py /work/platforms/isaacsim/spawn_deer.py "$@" ;;
    calibrate) run_py /work/platforms/isaacsim/calibrate.py "$@" ;;
    menagerie)
        run_py /work/platforms/isaacsim/menagerie.py "$@"
        # menagerie.py captures at 30 fps; the mp4 keeps 30, the gif decimates to 15
        # via its palette filter to keep the file size sane.
        if [[ " $* " == *" --record "* ]]; then
            out="$HERE/out"; frames="$out/frames"
            ffmpeg -loglevel error -y -framerate 30 -i "$frames/menagerie_%04d.png" \
                   -vf format=yuv420p -c:v libx264 -movflags +faststart "$out/menagerie.mp4"
            ffmpeg -loglevel error -y -framerate 30 -i "$frames/menagerie_%04d.png" \
                   -vf "fps=15,scale=560:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=64[p];[s1][p]paletteuse=dither=bayer:bayer_scale=5" \
                   "$out/menagerie.gif"
            echo "wrote $out/menagerie.{mp4,gif}"
        fi
        ;;
    pilot)
        run_py /work/platforms/isaacsim/pilot_deer.py "$@"
        # --record wrote PNG frames; stitch them into mp4/gif with the host's ffmpeg.
        if [[ " $* " == *" --record "* ]]; then
            out="$HERE/out"; frames="$out/frames"
            ffmpeg -loglevel error -y -framerate 30 -i "$frames/deer_pilot_%04d.png" \
                   -vf format=yuv420p -c:v libx264 -movflags +faststart "$out/deer_pilot.mp4"
            ffmpeg -loglevel error -y -framerate 30 -i "$frames/deer_pilot_%04d.png" \
                   -vf "fps=15,scale=420:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=48[p];[s1][p]paletteuse=dither=bayer:bayer_scale=5" \
                   "$out/deer_pilot.gif"
            echo "wrote $out/deer_pilot.{mp4,gif}"
        fi
        ;;
    *)       echo "usage: $0 {convert|spawn|pilot|menagerie|calibrate} [args]" >&2; exit 2 ;;
esac
