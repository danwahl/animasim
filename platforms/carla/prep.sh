#!/usr/bin/env bash
# Bake CARLA-ready static-prop FBXs and assemble the standalone import package that
# CARLA's cooker consumes. This is the only step that needs Blender; point $BLENDER at
# it if it isn't on PATH (e.g. BLENDER=~/Downloads/blender-5.1.1-linux-x64/blender).
#
# Usage:
#   bash prep.sh                 # all 12 animals from the registry
#   bash prep.sh deer wolf       # specific animals
#
# Source FBXs come from assets/source/fbx/<Stem>.fbx (vendored) or
# $ANIMASIM_SOURCE_PACK/FBX/<Stem>.fbx (a Quaternius pack you have on disk). Output:
# assets/generated/fbx/<animal>.fbx (committed) + platforms/carla/out/import/AnimaSim/
# (the import tree, gitignored). Cooking the tree into a drop-in package needs a CARLA
# build — see README.md.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
BLENDER="${BLENDER:-blender}"
PKG="$HERE/out/import/AnimaSim"

if ! command -v "$BLENDER" >/dev/null 2>&1; then
    echo "Blender not found. Install it or set BLENDER=/path/to/blender." >&2
    exit 1
fi

# Read the animal registry once: "<name>\t<source_stem>\t<real_height_m>" per row.
REGISTRY=$(uv run --directory "$REPO" python -c "
from animasim.config import REGISTRY
for a in REGISTRY.values():
    print(f'{a.name}\t{a.source_stem}\t{a.real_height_m}')
")

if [ $# -gt 0 ]; then
    SELECTED=("$@")
else
    SELECTED=()
    while IFS= read -r line; do SELECTED+=("${line%%	*}"); done <<<"$REGISTRY"
fi

mkdir -p "$PKG"
for animal in "${SELECTED[@]}"; do
    row=$(awk -v a="$animal" '$1 == a {print; exit}' <<<"$REGISTRY")
    if [ -z "$row" ]; then
        echo "  $animal: not in registry; skipping" >&2
        continue
    fi
    stem=$(cut -f2 <<<"$row")
    height=$(cut -f3 <<<"$row")
    if [ -f "$REPO/assets/source/fbx/$stem.fbx" ]; then
        src="$REPO/assets/source/fbx/$stem.fbx"
    elif [ -n "${ANIMASIM_SOURCE_PACK:-}" ] && [ -f "$ANIMASIM_SOURCE_PACK/FBX/$stem.fbx" ]; then
        src="$ANIMASIM_SOURCE_PACK/FBX/$stem.fbx"
    else
        echo "  $animal: source FBX ($stem.fbx) not found in vendored or \$ANIMASIM_SOURCE_PACK/FBX/" >&2
        continue
    fi
    fbx="$REPO/assets/generated/fbx/$animal.fbx"
    "$BLENDER" --background --factory-startup --python "$HERE/prep_fbx.py" -- \
        --src "$src" --dst "$fbx" --height "$height" >/dev/null
    mkdir -p "$PKG/Props/$stem"
    cp "$fbx" "$PKG/Props/$stem/SM_$stem.fbx"
    echo "  $animal -> Props/$stem/SM_$stem.fbx (h=${height}m)"
done

cp "$HERE/AnimaSim.json" "$PKG/AnimaSim.json"
echo "import package: ${PKG#"$REPO"/}"
echo "next: cook with docker_tools.py — see platforms/carla/README.md"
