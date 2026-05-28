"""Conversion pipeline: source animal -> per-platform assets.

Most of the work is pure Python (run via uv); only the OBJ -> .osgb step needs a
container (OpenSceneGraph's ``osgconv``, see docker/pipeline.Dockerfile). USD is
produced separately by the Isaac Sim container's glTF importer (platforms/isaacsim/).

Source files are vendored under ``assets/source/<format>/`` (Git LFS) and the derived
artifacts land in ``assets/generated/<format>/``, mirroring that grouping:
  glb/<animal>.glb       interchange mesh + skeleton + ALL animation clips (from source glTF)
  osgb/<animal>.osgb     esmini scene-graph model (from the source OBJ)
  metadata/<animal>.json source bounding box, up axis, and scale-to-meters factor
  mjcf/<animal>/         MuJoCo model split by material (from the source OBJ, via obj2mjcf)
  usd/animals/<animal>/  Isaac UsdSkel (produced by the Isaac container; see below)

The static OBJ used by esmini/MuJoCo is the vendored ``assets/source/obj/<Stem>.obj``.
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
    if vendored.exists():
        return vendored
    src = config.source_file(animal, kind, override)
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


_BLENDER_EXPORT_GLB = Path(__file__).resolve().parent / "blender" / "export_glb.py"


def _blender_bin() -> str:
    """Locate Blender for the re-rig step: $BLENDER, else `blender` on PATH."""
    cand = os.environ.get("BLENDER", "blender")
    if shutil.which(cand) or Path(cand).expanduser().exists():
        return cand
    raise FileNotFoundError(
        f"Blender not found ({cand!r}); needed to re-rig a bone-parented mesh. Install it "
        "or set BLENDER=/path/to/blender."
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


def _gltf_to_glb(src_gltf: Path, dst_glb: Path, scale: float) -> None:
    """Repackage a (self-contained) .gltf into a binary .glb. Multiplies the scene's root
    node scale by `scale` so the glb (and anything derived from it, like Isaac's USD) is
    already at real-world size — no downstream scale step needed. Preserves all clips.

    Animals whose source has a rigidly bone-parented mesh (the stag's antlers) are first
    re-rigged through Blender (weld it into the skin) so the skeleton drives it; the reloaded
    glb is then scaled here exactly like every other animal's."""
    import tempfile

    from pygltflib import GLTF2, BufferFormat

    gltf = GLTF2().load(str(src_gltf))
    if _needs_rig_normalize(gltf):
        with tempfile.TemporaryDirectory() as tmp:
            rerigged = Path(tmp) / f"{src_gltf.stem}.glb"
            subprocess.run(
                [_blender_bin(), "--background", "--factory-startup",
                 "--python", str(_BLENDER_EXPORT_GLB), "--",
                 "--src", str(src_gltf), "--dst", str(rerigged)],
                check=True,
            )
            gltf = GLTF2().load(str(rerigged))
        _log(f"glb  : re-rigged bone-parented mesh in {src_gltf.stem} via Blender")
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
        "source_stem": animal.source_stem,
        "rig": animal.rig,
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
    orientation, and keeps only the visual geoms (the deer is a static prop)."""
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
        for mesh in root.iter("mesh"):
            mesh.set("scale", f"{scale:.6f} {scale:.6f} {scale:.6f}")
        body = root.find(".//body")
        body.set("euler", "1.5708 0 0")  # source is Y-up; +90deg X stands it up in MuJoCo's Z-up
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
    gltf = _ensure_vendored(animal, "gltf", source_override)
    obj = _ensure_vendored(animal, "obj", source_override)

    meta = _write_metadata(animal, obj, meta_path)
    scale = meta["scale_to_meters"]
    _gltf_to_glb(gltf, glb, scale)

    if "esmini" in platforms:
        if docker_available():
            _osgconv(obj, osgb, scale)
        else:
            _log("docker unavailable; skipping .osgb (run `animasim convert` on a docker host)")

    if "mujoco" in platforms:
        _obj_to_mjcf(obj, config.generated_mjcf(animal), meta["scale_to_meters"])

    # CARLA needs the FBX as its import artifact; vendor it for the pilot animal.
    if "carla" in platforms or animal.name == "deer":
        try:
            _ensure_vendored(animal, "fbx", source_override)
        except FileNotFoundError:
            _log("FBX not found; skipping (CARLA artifact)")

    if "carla" in platforms:
        _log(
            "CARLA: run `platforms/carla/prep.sh` (Blender) to bake the vendored FBX into a "
            "CARLA-ready static prop (generated separately, like USD)."
        )

    if "isaac" in platforms:
        _log(
            "USD: run `platforms/isaacsim/run.sh convert` (Isaac container) to import "
            f"{animal.name}.glb -> USD (preserves all {animal.clip_count} clips)."
        )

    _log(f"done: {_rel(config.GENERATED_DIR)} ({animal.name})")
    return meta
