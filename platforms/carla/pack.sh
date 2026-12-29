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

# carla-pack init sets the pack's version and description once; keep an existing pack's in step.
DESCRIPTION='AnimaSim animals as static props (static.prop.<animal>) and walkers (walker.pedestrian.<animal>)'
PACKDIR="$CARLA1/carla/Unreal/CarlaUnreal/Plugins/Packs/AnimaSim"
if [ -f "$PACKDIR/carla-pack.json" ]; then
  python3 - "$PACKDIR" "$VERSION" "$DESCRIPTION" <<'PY'
import json, re, sys
d, v, desc = sys.argv[1:]
m = json.load(open(f"{d}/carla-pack.json")); m["version"] = v
json.dump(m, open(f"{d}/carla-pack.json", "w"), indent=2)
u = open(f"{d}/AnimaSim.uplugin").read()
u = re.sub(r'"VersionName": "[^"]*"', f'"VersionName": "{v}"', u)
open(f"{d}/AnimaSim.uplugin", "w").write(re.sub(r'"Description": "[^"]*"', f'"Description": "{desc}"', u))
PY
fi

# The editor job: every animal in the manifest, by its FBX in the import tree, as a prop and as a
# walker. A walker's clips are Idle and its gaits, each with the body speed that keeps its planted
# feet still and the speed from which it plays (animasim.gaits); its capsule spans half the body's
# length, as CARLA's walkers stand upright.
mkdir -p "$HERE/out/pack"
uv run --directory "$REPO" python - "$HERE/AnimaSim.json" "$HERE/out/pack/job.json" <<'PY'
import json, sys
import numpy as np
from animasim import gaits, hulls
from animasim.config import REGISTRY
IMPORT = "/workspaces/animasim/platforms/carla/out/import/AnimaSim/"
props = json.load(open(sys.argv[1]))["props"]
walkers = []
for a in REGISTRY.values():
    h = hulls.load(a.name)
    w, l, _ = np.ptp(hulls.standing(h["clips"]["Walk"]["clip"]), axis=0)
    r = max(w / 2, l / 4)
    walkers.append({"name": a.source_stem, "id": a.name,
                    "fbx": f"{IMPORT}Walkers/{a.source_stem}/SK_{a.source_stem}.fbx",
                    "clips": [["Idle", 0, 0]]
                    + [[c, round(v, 4), round(start, 4)] for c, (start, v) in gaits.ranges(a).items()],
                    "capsule": [round(r, 4), round(max(a.real_height_m / 2, r), 4)]})
job = {"result": "/workspaces/animasim/platforms/carla/out/pack/imported.json",
       "props": [{"name": p["name"], "fbx": IMPORT + p["source"].removeprefix("./")} for p in props],
       "walkers": walkers}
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
  --description '$DESCRIPTION'
# A commandlet only loads the pack with ExplicitlyLoaded off (Docs/content_authoring_packs.md).
cp \$PLUGIN /tmp/uplugin && trap 'cp /tmp/uplugin \$PLUGIN' EXIT
rm -f /workspaces/animasim/platforms/carla/out/pack/imported.json
sed -i 's/\"ExplicitlyLoaded\": true/\"ExplicitlyLoaded\": false/' \$PLUGIN
\$CARLA_UNREAL_ENGINE_PATH/Engine/Binaries/Linux/UnrealEditor-Cmd \$PWD/Unreal/CarlaUnreal/CarlaUnreal.uproject \
  -run=pythonscript -script=/workspaces/animasim/platforms/carla/ue5_import.py \
  -EnablePlugins=AnimaSim -NullRHI -unattended -nosplash > /workspaces/animasim/platforms/carla/out/pack/import.log 2>&1 \
  || echo 'the import failed; see platforms/carla/out/pack/import.log' >&2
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
job = {w['name']: w for w in json.load(open('/workspaces/animasim/platforms/carla/out/pack/job.json'))['walkers']}
walkers = []
for w in res['walkers']:
    speeds = [v for _, v, _ in job[w['name']]['clips']]
    speeds += speeds[-1:] * (3 - len(speeds))  # CARLA's examples read [1] walk, [2] run
    walkers.append({'Id': job[w['name']]['id'], 'Class': w['class'], 'Gender': 'Other', 'Age': 'Adult',
                    'Speeds': [{'Speed': v} for v in speeds], 'Generation': 2, 'CanUseWheelChair': False})
    print(w['name'], w['dims_m'], speeds)
json.dump({'Walkers': walkers}, open('/workspaces/animasim/platforms/carla/out/pack/AnimaSim.Walkers.json', 'w'), indent=2)
if res['errors']:
    raise SystemExit(json.dumps(res['errors'], indent=1))
PY
\$PACK add AnimaSim --props /workspaces/animasim/platforms/carla/out/pack/AnimaSim.Package.json
\$PACK add AnimaSim --walkers /workspaces/animasim/platforms/carla/out/pack/AnimaSim.Walkers.json
\$PACK build AnimaSim --base $BASE
ls -la Unreal/CarlaUnreal/Plugins/Packs/AnimaSim/Saved/CarlaPack/out/
"
