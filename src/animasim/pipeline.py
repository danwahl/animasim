"""Conversion pipeline: source animal -> per-platform assets.

Most of the work is pure Python (run via uv); only the OBJ -> .osgb step needs a
container (OpenSceneGraph's ``osgconv``, see docker/pipeline.Dockerfile). USD is
produced separately by the Isaac Sim container's glTF importer (platforms/isaacsim/).

Source files are vendored under ``assets/source/<pack>/<format>/`` (Git LFS) and the derived
artifacts land in ``assets/generated/<format>/``:
  glb/<animal>.glb       interchange mesh + skeleton + ALL animation clips (source glTF/glb)
  obj/<animal>.obj       rest-pose OBJ exported from the animated source, for packs that ship no OBJ
  osgb/<animal>.osgb     esmini scene-graph model (from the source OBJ)
  metadata/<animal>.json source bounding box, up axis, and scale-to-meters factor
  mjcf/<animal>/         MuJoCo model split by material (from the source OBJ, via obj2mjcf)
  usd/animals/<animal>/  Isaac UsdSkel (produced by the Isaac container; see below)

The static OBJ used by esmini/MuJoCo is the vendored ``assets/source/<pack>/obj/<Stem>.obj``,
or ``obj/<animal>.obj`` above when the pack ships none.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from . import config
from .config import Animal

IMAGE = "animasim/pipeline:latest"
DOCKERFILE = config.REPO_ROOT / "docker" / "pipeline.Dockerfile"


def _log(msg: str) -> None:
    print(f"[animasim] {msg}")


def _rel(path: Path) -> str:
    return str(path.relative_to(config.REPO_ROOT))


# --- vendoring ---------------------------------------------------------------------


def _ensure_vendored(animal: Animal, kind: str, override: Path | None) -> Path:
    """Copy a source file (and OBJ's .mtl sidecar) into assets/source/ if not present."""
    vendored = config.vendored_path(animal, kind)
    src = config.source_file(animal, kind, override)  # rejects an un-pulled LFS pointer
    if src == vendored:
        return vendored
    vendored.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, vendored)
    _log(f"vendored {_rel(vendored)}")
    if kind == "obj":
        src_mtl = src.with_suffix(".mtl")
        if src_mtl.exists():
            shutil.copyfile(src_mtl, vendored.with_suffix(".mtl"))
            _log(f"vendored {_rel(vendored.with_suffix('.mtl'))}")
    return vendored


# --- conversion steps --------------------------------------------------------------


_BLENDER_DIR = Path(__file__).resolve().parent / "blender"


def _blender_bin() -> str:
    """Locate Blender: $BLENDER, else `blender` on PATH."""
    cand = os.environ.get("BLENDER", "blender")
    if shutil.which(cand) or Path(cand).expanduser().exists():
        return cand
    raise FileNotFoundError(
        f"Blender not found ({cand!r}); needed to re-rig a bone-parented mesh or export an "
        "OBJ. Install it or set BLENDER=/path/to/blender."
    )


def _needs_rig_normalize(gltf) -> bool:
    """True if the glTF is skinned yet a mesh primitive carries no skin weights — i.e. a
    rigidly bone-parented accessory (the stag's antlers) our skinned exports would otherwise
    leave un-animated. Such animals are re-rigged in Blender; the rest take the fast path."""
    if not gltf.skins:
        return False
    return any(
        prim.attributes is None or prim.attributes.JOINTS_0 is None
        for mesh in gltf.meshes
        for prim in mesh.primitives
    )


def _blender(script: str, src: Path, dst: Path) -> None:
    subprocess.run(
        [_blender_bin(), "--background", "--factory-startup",
         "--python", str(_BLENDER_DIR / script), "--", "--src", str(src), "--dst", str(dst)],
        check=True,
    )


def _to_glb(src: Path, dst_glb: Path, scale: float) -> None:
    """Package an animated source (.gltf or .glb) as a binary .glb. Multiplies the scene's
    root node scale by `scale` so the glb (and anything derived from it, like Isaac's USD)
    is already at real-world size, with no downstream scale step. Preserves all clips.

    A glTF with a rigidly bone-parented mesh (the stag's antlers) is exported through
    Blender, which welds the mesh into the skin so the skeleton drives it. The exported glb
    is then scaled here exactly like every other animal's."""
    import tempfile

    from pygltflib import GLTF2, BufferFormat

    with tempfile.TemporaryDirectory() as tmp:
        exported = Path(tmp) / f"{src.stem}.glb"
        gltf = GLTF2().load(str(src))
        if _needs_rig_normalize(gltf):
            _blender("export_glb.py", src, exported)
            gltf = GLTF2().load(str(exported))
            _log(f"glb  : re-rigged bone-parented mesh in {src.stem} via Blender")
        for scene in gltf.scenes:
            for node_idx in scene.nodes:
                node = gltf.nodes[node_idx]
                existing = node.scale or [1.0, 1.0, 1.0]
                node.scale = [existing[i] * scale for i in range(3)]
        gltf.convert_buffers(BufferFormat.BINARYBLOB)
        gltf.save_binary(str(dst_glb))
    _log(f"glb  -> {dst_glb.name} ({dst_glb.stat().st_size // 1024} KiB)")


def obj_bounds(obj_path: Path) -> tuple[list[float], list[float]]:
    """Return (min_xyz, max_xyz) over the OBJ vertex positions."""
    lo = [float("inf")] * 3
    hi = [float("-inf")] * 3
    with obj_path.open() as fh:
        for line in fh:
            if line.startswith("v "):
                x, y, z = (float(v) for v in line.split()[1:4])
                for i, c in enumerate((x, y, z)):
                    lo[i] = min(lo[i], c)
                    hi[i] = max(hi[i], c)
    return lo, hi


def _write_metadata(animal: Animal, obj_path: Path, dst: Path) -> dict:
    lo, hi = obj_bounds(obj_path)
    size = [hi[i] - lo[i] for i in range(3)]
    height_units = size[1]  # source is Y-up
    scale = animal.real_height_m / height_units if height_units else 1.0
    meta = {
        "animal": animal.name,
        "source": {
            "title": animal.source.title,
            "author": animal.source.author,
            "url": animal.source.url,
            "licence": animal.source.licence,
            "retrieved": animal.source.retrieved,
        },
        "source_stem": animal.source_stem,
        "rig": animal.rig.name,
        "skeleton": animal.rig.skeleton,
        "clip_count": animal.clip_count,
        "up_axis": "Y",
        "source_bbox_units": {"min": lo, "max": hi, "size": size},
        "real_height_m": animal.real_height_m,
        "scale_to_meters": scale,
        "bbox_m": list(animal.bbox_m),
    }
    dst.write_text(json.dumps(meta, indent=2) + "\n")
    _log(f"meta -> {dst.name} (scale_to_meters={scale:.4f})")
    return meta


def docker_available() -> bool:
    try:
        return subprocess.run(["docker", "info"], capture_output=True).returncode == 0
    except FileNotFoundError:
        return False


def _ensure_image() -> None:
    inspect = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True)
    if inspect.returncode != 0:
        _log(f"building docker image {IMAGE} ...")
        subprocess.run(
            ["docker", "build", "-f", str(DOCKERFILE), "-t", IMAGE, str(DOCKERFILE.parent)],
            check=True,
        )


# Yaw +90deg about the up (Z) axis so the model's nose-to-tail axis points along esmini's
# forward (+X).
_OSGCONV_ORIENT = "90-0,0,1"


def _osgconv(obj_path: Path, osgb_path: Path, scale: float) -> None:
    """OBJ -> .osgb via osgconv in the pipeline container (repo mounted at /work). Applies
    real-world scale so the .osgb consumer (esmini) doesn't need scaleMode=ModelToBB.
    ``--use-world-frame`` scales around world origin instead of the bounding-sphere centre,
    so the source's feet-at-y=0 land at z=0 in the osgb (no float above the ground)."""
    _ensure_image()
    root = config.REPO_ROOT
    src = f"/work/{obj_path.relative_to(root)}"
    dst = f"/work/{osgb_path.relative_to(root)}"
    subprocess.run(
        ["docker", "run", "--rm", "-v", f"{root}:/work", IMAGE,
         "osgconv", "-o", _OSGCONV_ORIENT, "--use-world-frame",
         "-s", f"{scale},{scale},{scale}", src, dst],
        check=True,
    )
    _log(f"osgb -> {osgb_path.name} ({osgb_path.stat().st_size // 1024} KiB)")


def _obj_to_mjcf(obj_path: Path, dst: Path, scale: float) -> None:
    """OBJ -> MuJoCo MJCF via obj2mjcf, split by material so the source's per-material colors
    survive (a single mesh would flatten them to one). Bakes in real-world scale and Z-up
    orientation, and keeps only the visual geoms (animals are static props). Every name
    (model, body, meshes, materials) is or starts with the animal's name, so several animals'
    MJCF merge into one scene without clashes even when their packs share a file stem."""
    import shutil
    import tempfile
    import xml.etree.ElementTree as ET

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copy(obj_path, work / obj_path.name)
        mtl = obj_path.with_suffix(".mtl")
        if mtl.exists():
            shutil.copy(mtl, work / mtl.name)
        subprocess.run(
            ["obj2mjcf", "--obj-dir", str(work), "--save-mjcf"],
            check=True, capture_output=True, text=True,
        )

        out = work / obj_path.stem  # obj2mjcf writes <stem>/ with split meshes + <stem>.xml
        xml = out / f"{obj_path.stem}.xml"
        tree = ET.parse(xml)
        root = tree.getroot()
        name = dst.stem
        root.set("model", name)

        def part(mesh_ref: str) -> str:
            # obj2mjcf writes <stem>_<i> per material, or plain <stem> for a single material.
            return mesh_ref.removeprefix(obj_path.stem).lstrip("_") or "0"

        for mesh in root.iter("mesh"):
            mesh.set("name", f"{name}_{part(Path(mesh.get('file')).stem)}")
            mesh.set("scale", f"{scale:.6f} {scale:.6f} {scale:.6f}")
        for material in root.iter("material"):
            material.set("name", f"{name}_{material.get('name')}")
        body = root.find(".//body")
        body.set("name", name)
        # Source is Y-up; +90deg about X stands it up in MuJoCo's Z-up. A quaternion, since
        # euler is read in the including model's angle unit (degrees unless it says radian).
        body.set("quat", "0.707107 0.707107 0 0")
        for geom in body.findall("geom"):
            geom.set("mesh", f"{name}_{part(geom.get('mesh'))}")
            if geom.get("material"):
                geom.set("material", f"{name}_{geom.get('material')}")
        for geom in body.findall("geom"):
            if geom.get("class") == "collision":
                body.remove(geom)
        defaults = root.find("default")
        for d in defaults.findall("default"):
            if d.get("class") == "collision":
                defaults.remove(d)
        ET.indent(tree)
        tree.write(xml)

        dst.parent.mkdir(parents=True, exist_ok=True)
        for old in dst.parent.iterdir():
            old.unlink()
        for f in out.iterdir():
            shutil.move(str(f), dst.parent / f.name)
        (dst.parent / f"{obj_path.stem}.xml").rename(dst)
    _log(f"mjcf -> {dst.name} (+{len(list(dst.parent.glob('*.obj')))} material meshes)")


# --- entry point -------------------------------------------------------------------


def convert_animal(
    animal: Animal,
    platforms: list[str] | None = None,
    source_override: Path | None = None,
) -> dict:
    """Convert one animal into per-platform assets. Returns the metadata dict."""
    platforms = platforms or ["esmini", "mujoco", "isaac"]
    glb, osgb, meta_path = (
        config.generated_glb(animal),
        config.generated_osgb(animal),
        config.generated_metadata(animal),
    )
    for p in (glb, osgb, meta_path):
        p.parent.mkdir(parents=True, exist_ok=True)
    _log(f"converting {animal.name} (platforms: {', '.join(platforms)})")

    # Vendor source, then derive artifacts from the vendored copies.
    animated = _ensure_vendored(animal, animal.source.animated, source_override)
    if "obj" in animal.source.formats:
        obj = _ensure_vendored(animal, "obj", source_override)
    else:
        obj = config.generated_obj(animal)
        _blender("export_obj.py", animated, obj)
        _log(f"obj  -> {obj.name} (rest pose, exported from {animated.name})")

    meta = _write_metadata(animal, obj, meta_path)
    scale = meta["scale_to_meters"]
    _to_glb(animated, glb, scale)

    if "esmini" in platforms:
        if docker_available():
            _osgconv(obj, osgb, scale)
        else:
            _log("docker unavailable; skipping .osgb (run `animasim convert` on a docker host)")

    if "mujoco" in platforms:
        _obj_to_mjcf(obj, config.generated_mjcf(animal), meta["scale_to_meters"])

    # Vendor the FBX when the pack ships one: platforms/carla/prep.sh bakes CARLA's prop
    # from it, else from the animated source.
    if "fbx" in animal.source.formats:
        _ensure_vendored(animal, "fbx", source_override)

    if "carla" in platforms:
        _log(
            "CARLA: run `platforms/carla/prep.sh` (Blender) to bake the vendored source into "
            "a CARLA-ready static prop (generated separately, like USD)."
        )

    if "isaac" in platforms:
        _log(
            "USD: run `platforms/isaacsim/run.sh convert` (Isaac container) to import "
            f"{animal.name}.glb -> USD (preserves all {animal.clip_count} clips)."
        )

    _log(f"done: {_rel(config.GENERATED_DIR)} ({animal.name})")
    return meta
