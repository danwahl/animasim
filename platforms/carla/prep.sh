#!/usr/bin/env bash
# Bake CARLA-ready static-prop and skinned walker FBXs and assemble the standalone import package that
# CARLA's cooker consumes. This is the only step that needs Blender; point $BLENDER at
# it if it isn't on PATH (e.g. BLENDER=~/Downloads/blender-5.1.1-linux-x64/blender).
#
# Usage:
#   bash prep.sh                 # every animal in the registry
#   bash prep.sh deer wolf       # specific animals
#
# Sources come from assets/source/<pack>/fbx/<Stem>.fbx, or the pack's glTF/glb when it
# ships no FBX (all vendored). Output:
# assets/generated/fbx/<animal>.fbx (committed) + platforms/carla/out/import/AnimaSim/
# (the import tree, gitignored, which also holds the textures each FBX names).
# Cooking the tree into a drop-in package needs a CARLA build — see README.md.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
BLENDER="${BLENDER:-blender}"
PKG="$HERE/out/import/AnimaSim"

if ! command -v "$BLENDER" >/dev/null 2>&1; then
    echo "Blender not found. Install it or set BLENDER=/path/to/blender." >&2
    exit 1
fi

# Read the animal registry once:
# "<name>\t<source_stem>\t<real_height_m>\t<source_path>\t<fur JSON list>\t<paw-scrape clips>".
REGISTRY=$(uv run --directory "$REPO" python -c "
import json
from animasim.config import REGISTRY, vendored_path
from animasim.pipeline import PAW_SCRAPES
from animasim.shading import TEXTURE_MEAN, TEXTURES_DIR, Fur, looks
for a in REGISTRY.values():
    kind = 'fbx' if 'fbx' in a.source.formats else a.source.animated
    fur = [{'materials': list(f.materials), 'span_m': f.span_m, 'mean': TEXTURE_MEAN[f.texture],
            'detail': str(TEXTURES_DIR / f.texture)}
           for f in dict.fromkeys(looks(a.name).values()) if isinstance(f, Fur)]
    print(f'{a.name}\t{a.source_stem}\t{a.real_height_m}\t{vendored_path(a, kind)}\t{json.dumps(fur)}\t{\",\".join(PAW_SCRAPES.get(a.name, ()))}')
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
    src=$(cut -f4 <<<"$row")
    fur=$(cut -f5 <<<"$row")
    scrapes=$(cut -f6 <<<"$row")
    if [ ! -f "$src" ]; then
        echo "  $animal: source not vendored at ${src#"$REPO"/}; import it first (see README)" >&2
        continue
    fi
    fbx="$REPO/assets/generated/fbx/$animal.fbx"
    fur_args=()
    if [ "$fur" != "[]" ]; then
        fur_args=(--fur "$fur")
    fi
    mkdir -p "$PKG/Props/$stem"
    "$BLENDER" --background --factory-startup --python "$HERE/prep_fbx.py" -- \
        --src "$src" --dst "$fbx" --animal "$animal" --textured-dst "$PKG/Props/$stem/SM_$stem.fbx" \
        --height "$height" ${fur_args[@]+"${fur_args[@]}"} >/dev/null
    mkdir -p "$PKG/Walkers/$stem"
    "$BLENDER" --background --factory-startup --python "$HERE/prep_fbx.py" -- \
        --src "$src" --animal "$animal" --skinned --paw-scrapes "$scrapes" --textured-dst "$PKG/Walkers/$stem/SK_$stem.fbx" \
        --height "$height" ${fur_args[@]+"${fur_args[@]}"} >/dev/null
    echo "  $animal -> Props/$stem/SM_$stem.fbx, Walkers/$stem/SK_$stem.fbx (h=${height}m)"
done

cp "$HERE/AnimaSim.json" "$PKG/AnimaSim.json"
echo "import package: ${PKG#"$REPO"/}"
echo "next: cook with docker_tools.py — see platforms/carla/README.md"
