#!/usr/bin/env bash
# Assemble the per-platform release tarballs into dist/:
#   animasim-esmini-<ver>.tar.gz     esmini catalog + .osgb meshes + example scenario
#   animasim-isaacsim-<ver>.tar.gz   the UsdSkel asset tree
# MuJoCo/glTF assets ship in the PyPI wheel; the CARLA package is built separately
# (platforms/carla/README.md).
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="$(grep -m1 '^version' "$REPO/pyproject.toml" | cut -d'"' -f2)"
OUT="$REPO/dist"
mkdir -p "$OUT"

# --- esmini pack ---------------------------------------------------------------
ESMINI="$(mktemp -d)/AnimaSim"
mkdir -p "$ESMINI"/{catalogs,models,textures,scenarios,roads}
cp "$REPO"/platforms/esmini/catalogs/*.xosc "$ESMINI/catalogs/"
cp "$REPO"/assets/generated/osgb/*.osgb     "$ESMINI/models/"
cp "$REPO"/assets/generated/textures/*_detail.png "$ESMINI/textures/"  # models/ reference ../textures
cp "$REPO"/platforms/esmini/scenarios/*.xosc "$ESMINI/scenarios/"
cp "$REPO"/platforms/esmini/roads/*.xodr     "$ESMINI/roads/"
cp "$REPO/LICENSE" "$ESMINI/"
cat > "$ESMINI/README.md" <<'EOF'
# AnimaSim — esmini asset pack

Animal models as OpenSCENARIO `Pedestrian` catalog entries
(`pedestrianCategory="animal"`) plus their OpenSceneGraph `.osgb` meshes, which read their
fur texture from `textures/` beside `models/`.

Extract anywhere, then in your scenario point a catalog location at `catalogs/` and
reference an animal by name:

    <CatalogLocations>
      <PedestrianCatalog><Directory path="<extracted>/AnimaSim/catalogs"/></PedestrianCatalog>
    </CatalogLocations>
    ...
    <CatalogReference catalogName="AnimalCatalog" entryName="deer"/>

Run with the meshes on esmini's search path:

    esmini --osc <your-scenario>.xosc --path <extracted>/AnimaSim/models

`scenarios/deer_crossing.xosc` is a runnable example (a deer crossing a highway, ego car
braking). It also uses esmini's bundled car model and road textures, so add esmini's demo
model pack to the search path as well: `--path <esmini>/resources/models`.
EOF
tar -czf "$OUT/animasim-esmini-$VERSION.tar.gz" -C "$(dirname "$ESMINI")" AnimaSim

# --- Isaac Sim pack ------------------------------------------------------------
ISAAC="$(mktemp -d)/AnimaSim"
mkdir -p "$ISAAC/textures"
cp -r "$REPO"/assets/generated/usd "$ISAAC/usd"
cp "$REPO"/assets/generated/textures/*_detail.png "$ISAAC/textures/"  # usd/ references ../textures
cp "$REPO/LICENSE" "$ISAAC/"
cat > "$ISAAC/README.md" <<'EOF'
# AnimaSim — Isaac Sim / USD asset pack

Animal models as UsdSkel assets — one `SkelAnimation` prim per animation clip.

Reference an animal by local path or HTTPS URL:

    add_reference_to_stage(
        usd_path="<extracted>/AnimaSim/usd/animals/deer/deer.usd",
        prim_path="/World/Deer",
    )
EOF
tar -czf "$OUT/animasim-isaacsim-$VERSION.tar.gz" -C "$(dirname "$ISAAC")" AnimaSim

echo "wrote:"
ls -lh "$OUT"/animasim-esmini-"$VERSION".tar.gz "$OUT"/animasim-isaacsim-"$VERSION".tar.gz | awk '{print "  "$5"  "$9}'
