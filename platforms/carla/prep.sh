#!/usr/bin/env bash
# Bake the CARLA-ready deer FBX and assemble the standalone import package that CARLA's
# cooker consumes. This is the only step that needs Blender; point $BLENDER at it if it
# isn't on PATH (e.g. BLENDER=~/Downloads/blender-5.1.1-linux-x64/blender).
#
# Output: assets/generated/fbx/deer.fbx (committed) + platforms/carla/out/import/AnimaSim/
# (the import tree, gitignored). Cooking the tree into a drop-in package needs a CARLA
# build — see README.md.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
BLENDER="${BLENDER:-blender}"

if ! command -v "$BLENDER" >/dev/null 2>&1; then
    echo "Blender not found. Install it or set BLENDER=/path/to/blender." >&2
    exit 1
fi

SRC="$REPO/assets/source/fbx/Deer.fbx"
FBX="$REPO/assets/generated/fbx/deer.fbx"
PKG="$HERE/out/import/AnimaSim"

"$BLENDER" --background --factory-startup --python "$HERE/prep_fbx.py" -- \
    --src "$SRC" --dst "$FBX" --height 1.4

mkdir -p "$PKG/Props/Deer"
cp "$FBX" "$PKG/Props/Deer/SM_Deer.fbx"
cp "$HERE/AnimaSim.json" "$PKG/AnimaSim.json"

echo "import package assembled at: ${PKG#"$REPO"/}"
echo "next: cook it into a drop-in package (needs a CARLA build) — see platforms/carla/README.md"
