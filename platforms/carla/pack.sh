#!/bin/bash
# Cook the AnimaSim content pack for CARLA 1.0 from the import tree prep.sh writes.
# Needs a CARLA 1.0 source build and its dev container (README, "CARLA 1.0"):
#   CARLA1=/path/with/carla+UnrealEngine5_carla bash platforms/carla/pack.sh
# -> $CARLA1/carla/Unreal/CarlaUnreal/Plugins/Packs/AnimaSim/Saved/CarlaPack/out/AnimaSim-<version>-carla-1.0-Linux.tar.gz
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
: "${CARLA1:?set CARLA1 to the folder holding carla/ and UnrealEngine5_carla/}"
BASE="${BASE:-/workspaces/scratch/CARLA_1.0_release-metadata.tar.gz}"
VERSION="$(grep -m1 '^version' "$REPO/pyproject.toml" | cut -d'"' -f2)"
IMPORT="$HERE/out/import/AnimaSim"
[ -d "$IMPORT/Props" ] || { echo "no import tree: run platforms/carla/prep.sh first" >&2; exit 1; }

# carla-pack init sets the pack's version once; keep an existing pack's in step.
PACKDIR="$CARLA1/carla/Unreal/CarlaUnreal/Plugins/Packs/AnimaSim"
if [ -f "$PACKDIR/carla-pack.json" ]; then
  python3 - "$PACKDIR" "$VERSION" <<'PY'
import json, re, sys
d, v = sys.argv[1], sys.argv[2]
m = json.load(open(f"{d}/carla-pack.json")); m["version"] = v
json.dump(m, open(f"{d}/carla-pack.json", "w"), indent=2)
u = open(f"{d}/AnimaSim.uplugin").read()
open(f"{d}/AnimaSim.uplugin", "w").write(re.sub(r'"VersionName": "[^"]*"', f'"VersionName": "{v}"', u))
PY
fi

# The editor job: every animal in the manifest, by its FBX in the import tree.
mkdir -p "$HERE/out/pack"
python3 - "$HERE/AnimaSim.json" "$HERE/out/pack/job.json" <<'PY'
import json, sys
props = json.load(open(sys.argv[1]))["props"]
job = {"result": "/workspaces/animasim/platforms/carla/out/pack/imported.json",
       "props": [{"name": p["name"], "fbx": "/workspaces/animasim/platforms/carla/out/import/AnimaSim/"
                  + p["source"].removeprefix("./")} for p in props]}
json.dump(job, open(sys.argv[2], "w"), indent=2)
PY

docker run --rm --name animasim-carla-pack --workdir /workspaces/carla --runtime=nvidia \
  -e NVIDIA_VISIBLE_DEVICES=all -e NVIDIA_DRIVER_CAPABILITIES=all \
  -e CARLA_UNREAL_ENGINE_PATH=/workspaces/unreal-engine \
  -e CARLA_PACK_JOB=/workspaces/animasim/platforms/carla/out/pack/job.json \
  --mount source=carla-development-ue5-22.04,target=/home/carla \
  -v "$CARLA1/UnrealEngine5_carla:/workspaces/unreal-engine" -v "$CARLA1/carla:/workspaces/carla" \
  -v "$CARLA1:/workspaces/scratch" -v "$REPO:/workspaces/animasim" \
  carla-development:ue5-22.04 bash -lc "
set -euo pipefail
PACK=Util/ContentPacks/carla-pack
PLUGIN=Unreal/CarlaUnreal/Plugins/Packs/AnimaSim/AnimaSim.uplugin
[ -f \$PLUGIN ] || \$PACK init AnimaSim --pack-version $VERSION \
  --description 'AnimaSim animals as static props (static.prop.<animal>)'
# A commandlet only loads the pack with ExplicitlyLoaded off (Docs/content_authoring_packs.md).
cp \$PLUGIN /tmp/uplugin && trap 'cp /tmp/uplugin \$PLUGIN' EXIT
sed -i 's/\"ExplicitlyLoaded\": true/\"ExplicitlyLoaded\": false/' \$PLUGIN
\$CARLA_UNREAL_ENGINE_PATH/Engine/Binaries/Linux/UnrealEditor-Cmd \$PWD/Unreal/CarlaUnreal/CarlaUnreal.uproject \
  -run=pythonscript -script=/workspaces/animasim/platforms/carla/ue5_import.py \
  -EnablePlugins=AnimaSim -NullRHI -unattended -nosplash > /workspaces/animasim/platforms/carla/out/pack/import.log 2>&1
cp /tmp/uplugin \$PLUGIN
python3 - <<'PY'
import json
res = json.load(open('/workspaces/animasim/platforms/carla/out/pack/imported.json'))
sizes = {p['name']: p['size'].capitalize() for p in json.load(open('/workspaces/animasim/platforms/carla/AnimaSim.json'))['props']}
props = []
for p in res['props']:
    (mesh,) = p['meshes']
    name = mesh['path'].rsplit('/', 1)[1]
    props.append({'name': p['name'], 'path': f\"{mesh['path']}.{name}\", 'size': sizes[p['name']]})
    print(p['name'], mesh['dims_m'], mesh['materials'], 'materials')
json.dump({'props': props}, open('/workspaces/animasim/platforms/carla/out/pack/AnimaSim.Package.json', 'w'), indent=2)
PY
\$PACK add AnimaSim --props /workspaces/animasim/platforms/carla/out/pack/AnimaSim.Package.json
\$PACK build AnimaSim --base $BASE
ls -la Unreal/CarlaUnreal/Plugins/Packs/AnimaSim/Saved/CarlaPack/out/
"
