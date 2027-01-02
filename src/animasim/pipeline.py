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


def _blender(script: str, src: Path, dst: Path, animal: Animal) -> None:
    subprocess.run(
        [_blender_bin(), "--background", "--factory-startup",
         "--python", str(_BLENDER_DIR / script), "--", "--src", str(src), "--dst", str(dst),
         "--animal", animal.name],
        check=True,
    )


def _fixups() -> set[str]:
    """The animals blender/fixups.py corrects; that module imports bpy only when it runs."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("fixups", _BLENDER_DIR / "fixups.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return set(module.FIXUPS)


# Clips where the source paws the ground with the front left hoof: the leg is still, then
# swings at about 600 deg/s from one key to the next, faster than any other motion in the clip.
PAW_SCRAPES = {
    "alpaca": ("Idle", "Eating"),
    "cow": ("Idle", "Eating"),
    "deer": ("Idle", "Eating"),
    "donkey": ("Idle", "Eating"),
    "horse": ("Idle", "Eating"),
    "stag": ("Idle",),
}


def _remove_paw_scrape(gltf, clip: str) -> None:
    """Hold the front left leg still through the scrape in `clip`: between the still keys on
    either side of it, each rotation and translation key of FrontShoulder.L, of IKFrontLeg.L
    (the IK target, which carries the hoof) and of the bones under them becomes an
    interpolation from one to the other. The scrape is where FrontLowerLeg.L turns fastest,
    and spans the keys around that which turn more than half a degree. Rewrites the keys in
    place in the binary blob."""
    import numpy as np

    from .hulls import _accessor, clip_name

    nodes = gltf.nodes
    leg, todo = set(), [i for i, n in enumerate(nodes) if n.name in ("FrontShoulder.L",
                                                                      "IKFrontLeg.L")]
    if len(todo) != 2:
        raise ValueError(f"{clip}: no FrontShoulder.L and IKFrontLeg.L")
    while todo:
        i = todo.pop()
        leg.add(i)
        todo += nodes[i].children or []
    anim = next(a for a in gltf.animations if clip_name(a.name) == clip)
    channels = {
        (nodes[c.target.node].name, c.target.path): anim.samplers[c.sampler]
        for c in anim.channels
        if c.target.node in leg and c.target.path in ("rotation", "translation")
    }

    lower = channels["FrontLowerLeg.L", "rotation"]
    times = _accessor(gltf, lower.input)[:, 0]
    q = _accessor(gltf, lower.output)
    turn = np.degrees(2 * np.arccos(np.clip(np.abs(np.sum(q[1:] * q[:-1], axis=1)), 0, 1)))
    if turn.max() < 10:
        raise ValueError(f"{clip}: FrontLowerLeg.L turns at most {turn.max():.1f} deg a key, "
                         "no paw scrape")
    k0 = k1 = int(turn.argmax())
    while k0 > 0 and turn[k0 - 1] > 0.5:
        k0 -= 1
    while k1 < len(turn) - 1 and turn[k1 + 1] > 0.5:
        k1 += 1
    k0, k1 = max(k0 - 1, 0), min(k1 + 2, len(times) - 1)

    blob = bytearray(gltf.binary_blob())
    for (name, path), sampler in channels.items():
        keys = _accessor(gltf, sampler.output)
        if np.all(keys == keys[0]):
            continue
        if not np.array_equal(_accessor(gltf, sampler.input)[:, 0], times):
            raise ValueError(f"{clip}: {name} is keyed at other times than FrontLowerLeg.L")
        if sum(s.output == sampler.output for a in gltf.animations for s in a.samplers) > 1:
            raise ValueError(f"{clip}: {name}'s {path} keys are shared with another clip")
        acc = gltf.accessors[sampler.output]
        view = gltf.bufferViews[acc.bufferView]
        if (sampler.interpolation or "LINEAR") != "LINEAR" or acc.sparse is not None:
            raise ValueError(f"{clip}: {name}'s {path} keys are not linear and dense")
        if acc.componentType != 5126 or view.byteStride not in (None, keys.shape[1] * 4):
            raise ValueError(f"{clip}: {name}'s {path} keys are not packed float32")
        a, b = keys[k0], keys[k1]
        if path == "rotation" and np.dot(a, b) < 0:
            keys[k1:] *= -1  # the same rotations, with no sign flip across the held keys
            b = keys[k1]
        u = ((times[k0 + 1:k1] - times[k0]) / (times[k1] - times[k0]))[:, None]
        held = a + u * (b - a)
        if path == "rotation":
            held /= np.linalg.norm(held, axis=1, keepdims=True)
        keys[k0 + 1:k1] = held
        start = (view.byteOffset or 0) + (acc.byteOffset or 0)
        blob[start:start + keys.size * 4] = keys.astype("<f4").tobytes()
        if acc.min:
            acc.min, acc.max = keys.min(axis=0).tolist(), keys.max(axis=0).tolist()
    gltf.set_binary_blob(bytes(blob))


def _to_glb(animal: Animal, src: Path, dst_glb: Path, scale: float, smooth: bool = True) -> None:
    """Package an animated source (.gltf or .glb) as a binary .glb. Multiplies the scene's
    root node scale by `scale` so the glb (and anything derived from it, like Isaac's USD)
    is already at real-world size, with no downstream scale step. Preserves all clips. With
    `smooth`, normals are creased smooth (_smooth_glb); otherwise they are the source's.

    A glTF with a rigidly bone-parented mesh (the stag's antlers) is exported through
    Blender, which welds the mesh into the skin so the skeleton drives it, and so is an
    animal with a fixup (blender/fixups.py). The exported glb is then scaled here exactly
    like every other animal's. The paw scrapes in PAW_SCRAPES are removed."""
    import tempfile

    from pygltflib import GLTF2, BufferFormat

    with tempfile.TemporaryDirectory() as tmp:
        exported = Path(tmp) / f"{src.stem}.glb"
        gltf = GLTF2().load(str(src))
        if _needs_rig_normalize(gltf) or animal.name in _fixups():
            _blender("export_glb.py", src, exported, animal)
            gltf = GLTF2().load(str(exported))
            _log(f"glb  : re-exported {src.stem} via Blender (rig weld, fixups)")
        for scene in gltf.scenes:
            for node_idx in scene.nodes:
                node = gltf.nodes[node_idx]
                existing = node.scale or [1.0, 1.0, 1.0]
                node.scale = [existing[i] * scale for i in range(3)]
        gltf.convert_buffers(BufferFormat.BINARYBLOB)
        for clip in PAW_SCRAPES.get(animal.name, ()):
            _remove_paw_scrape(gltf, clip)
            _log(f"glb  : removed the paw scrape from {clip}")
        if smooth:
            _smooth_glb(gltf)
        gltf.save_binary(str(dst_glb))
    _log(f"glb  -> {dst_glb.name} ({dst_glb.stat().st_size // 1024} KiB)")


def _smooth_glb(gltf) -> None:
    """Give every mesh creased smooth normals (shading.crease_normals). A vertex whose faces
    need different normals is split, carrying its skin weights and every other attribute, so
    no position or weight changes. All primitives of a mesh are smoothed together, so normals
    stay continuous across material boundaries. Rewrites the binary blob, which must be the
    only buffer and hold one tightly packed bufferView per accessor, each primitive indexed
    triangles with accessors of its own (as the packs' exporters write)."""
    import numpy as np

    from .shading import CREASE_DEG, crease_normals

    assert len(gltf.buffers) == 1, "one buffer"
    blob = gltf.binary_blob()
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
    dtype = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    views = [blob[(v.byteOffset or 0):(v.byteOffset or 0) + v.byteLength]
             for v in gltf.bufferViews]

    def read(i: int) -> np.ndarray:
        acc = gltf.accessors[i]
        assert acc.bufferView is not None and acc.sparse is None, "sparse or compressed"
        stride = gltf.bufferViews[acc.bufferView].byteStride
        assert stride in (None, acc_bytes(acc)), "interleaved accessor"
        return np.frombuffer(views[acc.bufferView], dtype[acc.componentType],
                             acc.count * ncomp[acc.type], acc.byteOffset or 0
                             ).reshape(acc.count, -1)

    def acc_bytes(acc) -> int:
        return np.dtype(dtype[acc.componentType]).itemsize * ncomp[acc.type]

    def write(i: int, values: np.ndarray) -> None:
        acc = gltf.accessors[i]
        assert sum(a.bufferView == acc.bufferView for a in gltf.accessors) == 1, "shared view"
        views[acc.bufferView] = values.astype(dtype[acc.componentType]).tobytes()
        gltf.bufferViews[acc.bufferView].byteStride = None
        acc.byteOffset, acc.count = 0, len(values)

    for mesh in gltf.meshes:
        prims = mesh.primitives
        assert all(not p.targets for p in prims), f"{mesh.name}: morph targets"
        assert all(p.indices is not None and p.mode in (None, 4) for p in prims), \
            f"{mesh.name}: not indexed triangles"
        used = [i for p in prims for i in [p.indices, *vars(p.attributes).values()]
                if isinstance(i, int)]
        assert len(used) == len(set(used)), f"{mesh.name}: primitives share an accessor"
        assert all(p.attributes.TANGENT is None for p in prims), f"{mesh.name}: tangents"
        pos = [read(p.attributes.POSITION).astype(np.float64) for p in prims]
        idx = [read(p.indices).reshape(-1, 3).astype(np.int64) for p in prims]
        base = np.cumsum([0] + [len(x) for x in pos])
        corner = crease_normals(np.concatenate(pos),
                                np.concatenate([t + b for t, b in zip(idx, base, strict=False)]),
                                CREASE_DEG)
        k = 0
        for prim, tris in zip(prims, idx, strict=True):
            n = corner[k:k + tris.size]
            k += tris.size
            key = np.concatenate([tris.reshape(-1, 1), np.round(n, 4)], axis=1)
            _, first, remap = np.unique(key, axis=0, return_index=True, return_inverse=True)
            src = tris.reshape(-1)[first]  # the original vertex behind each new one
            for name, i in vars(prim.attributes).items():
                if isinstance(i, int):
                    write(i, n[first] if name == "NORMAL" else read(i)[src])
            acc = gltf.accessors[prim.indices]
            if len(src) > np.iinfo(dtype[acc.componentType]).max:
                acc.componentType = 5125
            write(prim.indices, remap.reshape(-1))
            if acc.max:
                acc.min, acc.max = [0], [len(src) - 1]
            pos_acc = gltf.accessors[prim.attributes.POSITION]
            used_pos = read(prim.attributes.POSITION)
            pos_acc.min, pos_acc.max = used_pos.min(0).tolist(), used_pos.max(0).tolist()

    out = bytearray()
    for view, data in zip(gltf.bufferViews, views, strict=True):
        out += bytes(-len(out) % 4)
        view.byteOffset, view.byteLength = len(out), len(data)
        out += data
    gltf.buffers[0].byteLength = len(out)
    gltf.set_binary_blob(bytes(out))


def _smooth_obj(src: Path, dst: Path) -> None:
    """Write src with creased smooth normals (shading.crease_normals) to dst, beside a copy
    of its material file. Positions and faces are unchanged; each face corner points at its
    own normal."""
    import numpy as np

    from .shading import CREASE_DEG, crease_normals

    lines = src.read_text().splitlines()
    points = np.array([[float(x) for x in ln.split()[1:4]] for ln in lines
                       if ln.startswith("v ")])
    faces = [[(i - 1 if i > 0 else len(points) + i)
              for i in (int(c.split("/")[0]) for c in ln.split()[1:])]
             for ln in lines if ln.startswith("f ")]
    assert all(len(f) >= 3 for f in faces), f"{src.name}: a face with fewer than 3 corners"
    fan = [(f[0], f[i], f[i + 1]) for f in faces for i in range(1, len(f) - 1)]
    corner = crease_normals(points, np.array(fan), CREASE_DEG).reshape(-1, 3, 3)
    normals, k = [], 0  # a polygon's corner takes its normal from the first fan triangle
    for f in faces:
        normals += [corner[k, 0], corner[k, 1]] + [corner[k + i, 2] for i in range(len(f) - 2)]
        k += len(f) - 2
    uniq, ref = np.unique(np.round(normals, 6), axis=0, return_inverse=True)

    mtl = src.with_suffix(".mtl")
    out, n = [], 0
    for ln in lines:
        if ln.startswith("vn "):
            continue
        if ln.startswith("mtllib") and mtl.exists():
            ln = f"mtllib {dst.with_suffix('.mtl').name}"
        if ln.startswith("f ") and n == 0:  # normals just before the first face
            out += [f"vn {x:.6f} {y:.6f} {z:.6f}" for x, y, z in uniq]
        if ln.startswith("f "):
            corners = [c.split("/") for c in ln.split()[1:]]
            ln = "f " + " ".join(
                f"{c[0]}/{c[1] if len(c) > 1 else ''}/{ref[n + i] + 1}"
                for i, c in enumerate(corners))
            n += len(corners)
        out.append(ln)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("\n".join(out) + "\n")
    if mtl.exists() and mtl != dst.with_suffix(".mtl"):
        shutil.copy(mtl, dst.with_suffix(".mtl"))


def _texture_obj(obj: Path, animal: Animal, scale: float) -> None:
    """Give obj, in place, the animal's textured look (shading.TEXTURES) in the form every
    engine reads: box UVs on fur faces, in the shading module's span, or the source's own; fur
    materials get Kd = base colour / the texture's mean and map_Kd the shared detail texture,
    as the fur MDL does. Engines multiply the two, so the colour stays on the material and
    animals share grey textures; a colour baked into the texture would darken under MuJoCo's
    lighting, which saturates before the texture multiplies. Every material is matte (Ks 0) but a
    gloss, and Ka = Kd: the source's white Ka washes out untextured colours in OpenSceneGraph."""
    import os

    import numpy as np

    from .shading import TEXTURE_MEAN, TEXTURES_DIR, Fur, Gloss, looks

    named = looks(animal.name)

    def look_of(mat: str | None):  # glTF writes Blender's "Material.001" as "Material_001"
        return named.get(mat.replace(".", "_")) if mat else None

    mtl = obj.with_suffix(".mtl")
    out, mat, look, kd = [], None, None, {}
    for ln in mtl.read_text().splitlines():
        w = ln.split()
        if w[:1] == ["newmtl"]:
            mat = w[1]
            look = look_of(mat)
        elif w[:1] == ["Kd"]:
            mean = TEXTURE_MEAN[look.texture] if isinstance(look, Fur) else 1
            kd[mat] = np.array([float(x) for x in w[1:4]]) / mean
            rgb = " ".join(f"{c:.6f}" for c in np.minimum(kd[mat], 1))
            out += [f"Ka {rgb}", f"Kd {rgb}"]
            if isinstance(look, Fur):
                tex = Path(os.path.relpath(TEXTURES_DIR / look.texture, obj.parent)).as_posix()
                out.append(f"map_Kd {tex}")
            continue
        elif w[:1] in (["Ka"], ["map_Kd"]):
            continue
        elif w[:1] == ["Ks"]:
            ks = 0.5 if isinstance(look, Gloss) else 0
            ln = f"Ks {ks:.6f} {ks:.6f} {ks:.6f}"
        elif w[:1] == ["Ns"] and isinstance(look, Gloss):
            ln = f"Ns {1000 * (1 - look.roughness) ** 2:.6f}"
        out.append(ln)
    mtl.write_text("\n".join(out) + "\n")

    planes = np.array([[2, 1], [2, 0], [0, 1]])  # as shading.box_uvs: Y-up, body along +Z
    points, source, uvs, lines, look = [], [], [], [], None
    for ln in obj.read_text().splitlines():
        w = ln.split()
        if w[:1] == ["v"]:
            points.append([float(x) for x in w[1:4]])
        elif w[:1] == ["vt"]:
            source.append([float(x) for x in w[1:3]])
            continue
        elif w[:1] == ["usemtl"]:
            look = look_of(w[1])
        elif w[:1] == ["f"]:
            corners = [c.split("/") for c in w[1:]]
            if isinstance(look, Fur) and look.span_m is None:
                uv = np.array([source[int(c[1]) - 1] for c in corners])
            elif isinstance(look, Fur):
                p = np.array([points[int(c[0]) - 1 if int(c[0]) > 0 else int(c[0])]
                              for c in corners]) * scale
                n = sum(np.cross(p[i] - p[0], p[i + 1] - p[0]) for i in range(1, len(p) - 1))
                uv = p[:, planes[np.abs(n).argmax()]] / look.span_m
            else:
                uv = np.zeros((len(corners), 2))
            ids = []
            for c, u in zip(corners, uv, strict=True):
                uvs.append(u)
                ids.append(f"{c[0]}/{len(uvs)}/{c[2] if len(c) > 2 else ''}")
            ln = "f " + " ".join(ids)
        lines.append(ln)
    first = next(i for i, ln in enumerate(lines) if ln.startswith("f "))
    lines[first:first] = [f"vt {u:.5f} {v:.5f}" for u, v in uvs]
    obj.write_text("\n".join(lines) + "\n")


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


def _srgb_mtl(src: Path, dst: Path) -> None:
    """Write src's MTL to dst with Ka and Kd sRGB-encoded. A fur material (one with a map_Kd)
    holds its base colour over the texture's mean (_texture_obj), so its base is encoded and
    divided again; pale coats clip at 1, as they do in the linear MTL."""
    import numpy as np

    from .shading import TEXTURE_MEAN

    def encode(c):
        return np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055)

    blocks, block = [], []
    for ln in src.read_text().splitlines():
        if ln.startswith("newmtl ") and block:
            blocks.append(block)
            block = []
        block.append(ln)
    blocks.append(block)
    out = []
    for block in blocks:
        texture = next((Path(ln.split()[1]).name for ln in block if ln.startswith("map_Kd ")), None)
        mean = TEXTURE_MEAN[texture] if texture else 1
        for ln in block:
            w = ln.split()
            if w[:1] in (["Ka"], ["Kd"]):
                c = np.array([float(x) for x in w[1:4]])
                c = np.minimum(encode(c * mean) / mean, 1)
                ln = f"{w[0]} " + " ".join(f"{x:.6f}" for x in c)
            out.append(ln)
    dst.write_text("\n".join(out) + "\n")


def _osgconv(obj_path: Path, osgb_path: Path, scale: float) -> None:
    """OBJ -> .osgb via osgconv in the pipeline container (repo mounted at /work). Applies
    real-world scale so the .osgb consumer (esmini) doesn't need scaleMode=ModelToBB.
    ``--use-world-frame`` scales around world origin instead of the bounding-sphere centre,
    so the source's feet-at-y=0 land at z=0 in the osgb (no float above the ground).

    Textures stay external so every animal shares one file. osgconv records the path it
    loaded a texture from, inside the container, so a text .osgt pass rewrites it relative
    to the .osgb, where OpenSceneGraph looks first.

    esmini's fixed-function OpenSceneGraph shows a material colour as is, with no gamma, so
    the osgb is converted from a copy of the OBJ whose MTL holds the colours sRGB-encoded
    (_srgb_mtl); the OBJ's own linear colours suit MuJoCo, whose lighting is brighter."""
    import os

    from .shading import TEXTURES_DIR

    _ensure_image()
    root = config.REPO_ROOT
    copy = obj_path.with_name(f"{obj_path.stem}.osg.obj")
    text = obj_path.read_text()
    mtllib = f"mtllib {obj_path.stem}.mtl"
    if mtllib not in text:
        raise RuntimeError(f"{obj_path.name} has no '{mtllib}' line for the sRGB copy")
    src = f"/work/{copy.relative_to(root)}"
    dst = f"/work/{osgb_path.relative_to(root)}"
    tmp = f"{dst}.osgt"
    textures = Path(os.path.relpath(TEXTURES_DIR, osgb_path.parent)).as_posix()
    flags = "-O WriteImageHint=UseExternal"
    script = (
        f"osgconv -o {_OSGCONV_ORIENT} --use-world-frame -s {scale},{scale},{scale} {flags} "
        f"{src} {tmp} && "
        f"sed -i 's|FileName \"[^\"]*/{TEXTURES_DIR.name}/|FileName \"{textures}/|' {tmp} && "
        f"osgconv {flags} {tmp} {dst}; status=$?; rm -f {tmp}; exit $status"
    )
    try:
        copy.write_text(text.replace(mtllib, f"mtllib {copy.stem}.mtl", 1))
        _srgb_mtl(obj_path.with_suffix(".mtl"), copy.with_suffix(".mtl"))
        subprocess.run(["docker", "run", "--rm", "-v", f"{root}:/work", IMAGE, "bash", "-c",
                        script], check=True, stdout=subprocess.DEVNULL)
    finally:
        copy.unlink()
        copy.with_suffix(".mtl").unlink()
    _log(f"osgb -> {osgb_path.name} ({osgb_path.stat().st_size // 1024} KiB)")


def _obj_to_mjcf(obj_path: Path, dst: Path, scale: float) -> None:
    """OBJ -> MuJoCo MJCF via obj2mjcf, split by material so the source's per-material colors
    survive (a single mesh would flatten them to one). Bakes in real-world scale and Z-up
    orientation, and keeps only the visual geoms (``_add_collider`` adds the collider). Every name
    (model, body, meshes, materials) is or starts with the animal's name, so several animals'
    MJCF merge into one scene without clashes even when their packs share a file stem."""
    import os
    import shutil
    import tempfile
    import xml.etree.ElementTree as ET

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copy(obj_path, work / obj_path.name)
        mtl = obj_path.with_suffix(".mtl")
        textures, kd, mat = {}, {}, None  # material -> its texture's path; material -> Kd
        if mtl.exists():
            lines = []
            for line in mtl.read_text().splitlines():
                w = line.split(maxsplit=1)
                if w[:1] == ["newmtl"]:
                    mat = w[1].strip()
                elif w[:1] == ["Kd"]:
                    kd[mat] = w[1].strip()
                elif w[:1] == ["map_Kd"]:  # obj2mjcf reads textures beside the OBJ
                    path = (mtl.parent / w[1].strip()).resolve()
                    textures[mat] = path
                    shutil.copy(path, work / path.name)
                    line = f"map_Kd {path.name}"
                lines.append(line)
            (work / mtl.name).write_text("\n".join(lines) + "\n")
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
        # Textures stay in TEXTURES_DIR. MuJoCo multiplies them by rgba, which obj2mjcf drops for
        # textured materials, so restore Kd.
        asset = root.find("asset")
        for texture in asset.findall("texture"):
            asset.remove(texture)
        for path in dict.fromkeys(textures.values()):
            ET.SubElement(asset, "texture", type="2d", name=f"{name}_{path.stem}",
                          file=Path(os.path.relpath(path, dst.parent)).as_posix())
        for material in root.iter("material"):
            if material.get("texture"):
                material.set("texture", f"{name}_{textures[material.get('name')].stem}")
                material.set("rgba", f"{kd[material.get('name')]} 1")
            material.set("name", f"{name}_{material.get('name')}")
        body = root.find(".//body")
        body.set("name", name)
        for geom in body.findall("geom"):
            # Source is Y-up; +90deg about X stands it up in the body's Z-up frame (the hulls').
            # A quaternion, since euler is read in the including model's angle unit.
            geom.set("quat", "0.707107 0.707107 0 0")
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
            if f.suffix != ".png":  # obj2mjcf's texture copies; the MJCF points at the shared ones
                shutil.move(str(f), dst.parent / f.name)
        (dst.parent / f"{obj_path.stem}.xml").rename(dst)
        # obj2mjcf's material.mtl keeps only its last material; every split mesh names it, so
        # rewrite it whole for other OBJ readers (SAPIEN's URDF), the texture where MJCF has it.
        if mtl.exists():
            files = {path.name: path for path in textures.values()}
            lines = []
            for line in (work / mtl.name).read_text().splitlines():
                if line.startswith("map_Kd"):
                    path = files[line.split(maxsplit=1)[1]]
                    line = f"map_Kd {Path(os.path.relpath(path, dst.parent)).as_posix()}"
                lines.append(line)
            (dst.parent / "material.mtl").write_text("\n".join(lines) + "\n")
    _log(f"mjcf -> {dst.name} (+{len(list(dst.parent.glob('*.obj')))} material meshes)")


def _add_collider(animal: Animal) -> None:
    """Give the MJCF its collider and mass, and write the URDF of the same model: the trunk's
    rest-pose hull standing (``hulls.rest``), at the animal's mass spread evenly through it.
    The URDF shares the MJCF's meshes and material.mtl, and keeps its hull in an OBJ beside it."""
    import xml.etree.ElementTree as ET

    import numpy as np
    from scipy.spatial import ConvexHull

    from . import hulls
    from .shading import TEXTURE_MEAN

    def numbers(xs) -> str:
        return " ".join(f"{x:.6g}" for x in np.ravel(xs))

    hull = hulls.rest(animal)
    com, inertia = hulls.mass_properties(hull, animal.mass_kg)
    name = animal.name

    xml = config.generated_mjcf(animal)
    tree = ET.parse(xml)
    root = tree.getroot()
    asset, body = root.find("asset"), root.find(".//body")
    for parent, tag in ((asset, "mesh"), (body, "geom")):
        for old in parent.findall(f"{tag}[@name='{name}_collider']"):
            parent.remove(old)
    for old in body.findall("inertial"):
        body.remove(old)
    ET.SubElement(asset, "mesh", name=f"{name}_collider", vertex=numbers(hull))
    body.insert(0, ET.Element(
        "inertial", pos=numbers(com), mass=f"{animal.mass_kg:g}",
        fullinertia=numbers(inertia[[0, 1, 2, 0, 0, 1], [0, 1, 2, 1, 2, 2]]),
    ))
    ET.SubElement(body, "geom", name=f"{name}_collider", type="mesh", mesh=f"{name}_collider",
                  group="3")
    ET.indent(tree)
    tree.write(xml)

    urdf = config.generated_urdf(animal)
    urdf.parent.mkdir(parents=True, exist_ok=True)

    faces = ConvexHull(hull).simplices
    centre = hull.mean(axis=0)
    for f in faces:  # wind outward
        a, b, c = hull[f]
        if np.dot(np.cross(b - a, c - a), a - centre) < 0:
            f[[1, 2]] = f[[2, 1]]
    collider = urdf.with_name(f"{name}_collider.obj")
    collider.write_text("".join(f"v {numbers(v)}\n" for v in hull)
                        + "".join(f"f {numbers(f + 1)}\n" for f in faces))

    robot = ET.Element("robot", name=name)
    link = ET.SubElement(robot, "link", name=name)
    inertial = ET.SubElement(link, "inertial")
    ET.SubElement(inertial, "origin", xyz=numbers(com))
    ET.SubElement(inertial, "mass", value=f"{animal.mass_kg:g}")
    ET.SubElement(inertial, "inertia", **{
        k: f"{inertia[i, j]:.6g}"
        for k, (i, j) in zip(("ixx", "ixy", "ixz", "iyy", "iyz", "izz"),
                             ((0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)), strict=True)
    })
    # One visual per material mesh, coloured as its MJCF material. URDF readers take a texture
    # or a colour, not both, so the fur's detail texture is left out, and a furred material
    # keeps its coat colour: the MJCF's is that over the texture's mean (docs/fur.md).
    meshes = {m.get("name"): m for m in asset.findall("mesh")}
    files = {t.get("name"): Path(t.get("file")).name for t in asset.findall("texture")}
    rgba = {}
    for m in asset.findall("material"):
        r, g, b, a = (float(x) for x in m.get("rgba").split())
        mean = TEXTURE_MEAN[files[m.get("texture")]] if m.get("texture") else 1
        rgba[m.get("name")] = numbers([r * mean, g * mean, b * mean, a])
    for geom in body.findall("geom[@class='visual']"):
        mesh = meshes[geom.get("mesh")]
        visual = ET.SubElement(link, "visual")
        ET.SubElement(visual, "origin", rpy="1.5707963 0 0")
        geometry = ET.SubElement(visual, "geometry")
        ET.SubElement(geometry, "mesh", scale=mesh.get("scale"), filename=Path(
            os.path.relpath(xml.parent / mesh.get("file"), urdf.parent)).as_posix())
        material = ET.SubElement(visual, "material", name=geom.get("material"))
        ET.SubElement(material, "color", rgba=rgba[geom.get("material")])
    geometry = ET.SubElement(ET.SubElement(link, "collision"), "geometry")
    ET.SubElement(geometry, "mesh", filename=collider.name)
    tree = ET.ElementTree(robot)
    ET.indent(tree)
    tree.write(urdf, xml_declaration=True, encoding="utf-8")
    _log(f"collider -> {name}.xml, {urdf.name} ({len(hull)} vertices, {animal.mass_kg:g} kg)")


def _joint_weights(s):
    """Each vertex's weight on each joint of Skin s."""
    import numpy as np

    weights = np.zeros((len(s.positions), len(s.joints)))
    rows = np.repeat(np.arange(len(s.positions)), s.weights.shape[1])
    np.add.at(weights, (rows, s.vertex_joints.ravel()), s.weights.ravel())
    return weights


def skin_parts(s, own_uvs: bool = False):
    """The animated MJCF's skins for Skin s, one per glb material: (material, each skin
    vertex's source vertex, faces). A skin vertex is a position, a smoothing group of
    ``shading.crease_normals`` and a set of joint weights, and, for a skin drawn with the source's
    own UVs, a UV."""
    import numpy as np

    from .hulls import _Z_UP
    from .shading import CREASE_DEG, crease_normals

    vertices = s.positions @ _Z_UP[:3, :3].T
    _, position = np.unique(vertices.round(6), axis=0, return_inverse=True)
    normal = crease_normals(vertices, s.faces, CREASE_DEG).round(4)
    _, weight = np.unique(_joint_weights(s).round(4), axis=0, return_inverse=True)
    corner = s.faces.ravel()
    keys = np.c_[position.ravel()[corner], normal, weight.ravel()[corner]]
    if own_uvs:
        keys = np.c_[keys, s.uv[corner].round(5)]
    _, group = np.unique(keys, axis=0, return_inverse=True)
    group = group.ravel()
    first = np.zeros(group.max() + 1, int)
    first[group[::-1]] = corner[::-1]  # each group's source vertex
    grouped = group.reshape(-1, 3)
    parts = []
    for material in dict.fromkeys(s.materials):
        groups, faces = np.unique(grouped[s.materials == material], return_inverse=True)
        parts.append((material, first[groups], faces.reshape(-1, 3)))
    return parts


def _add_skin(animal: Animal) -> None:
    """Write the animated MJCF beside the static one: the glb's mesh as one MuJoCo skin per
    material, bound to a mocap body per joint, with each trunk bone's hulls on its body
    (``hulls.load``), and every joint's pose through each clip at ``Skin.times`` in an .npz
    of the same stem, for ``animasim.mujoco.Animation``. MuJoCo blends the bones linearly
    as the glb does; bones are rigid, so a clip that scales one (the spider's Attack) plays
    it unscaled. MuJoCo shades a skin by its own vertex normals, so each skin vertex is a
    position and smoothing group of ``shading.crease_normals``, as the static model is shaded;
    fur gets box UVs along each vertex's normal, or the source's own."""
    import xml.etree.ElementTree as ET

    import numpy as np

    from . import hulls
    from .shading import Fur, looks

    def numbers(xs) -> str:
        return " ".join(f"{x:.6g}" for x in np.ravel(xs))

    name = animal.name
    s = hulls.skin(animal)
    joints = [s.gltf.nodes[j].name for j in s.joints]
    bodies = [f"{name}_{j}" for j in joints]
    static = ET.parse(config.generated_mjcf(animal)).getroot()

    # Bind pose: each bone's rigid bind transform, Z-up, with the mesh in metres.
    z = hulls._Z_UP
    rest = s._world(None, 0.0)
    scale = np.cbrt(np.linalg.det((z @ rest[0] @ s.inverse_bind[0])[:3, :3]))
    binds = []
    for ib in s.inverse_bind:
        m = z @ np.linalg.inv(ib)
        u, _, vt = np.linalg.svd(m[:3, :3])
        binds.append(np.r_[m[:3, 3] * scale, hulls._quats([u @ vt])[0]])
    vertices = (s.positions @ z[:3, :3].T) * scale
    weights = _joint_weights(s)

    root = ET.Element("mujoco", model=f"{name}_skin")
    asset = ET.SubElement(root, "asset")
    for tag in ("texture", "material"):
        for e in static.find("asset").findall(tag):
            asset.append(e)
    world = ET.SubElement(root, "worldbody")
    stored = hulls.load(animal)
    poses = s.bone_poses()
    for joint, body in zip(joints, bodies, strict=True):
        m = poses[joint]
        b = ET.SubElement(world, "body", name=body, mocap="true", pos=numbers(m[:3, 3]),
                          quat=numbers(hulls._quats([m[:3, :3]])[0]))
        for i, v in enumerate(stored["bones"].get(joint, [])):
            ET.SubElement(asset, "mesh", name=f"{body}_{i}", vertex=numbers(v))
            ET.SubElement(b, "geom", name=f"{body}_{i}", type="mesh", mesh=f"{body}_{i}",
                          group="3")

    named = looks(name)
    own_uvs = any(isinstance(f, Fur) and f.span_m is None for f in named.values())
    deformable = ET.SubElement(root, "deformable")
    for gltf_material, used, faces in skin_parts(s, own_uvs):
        material = f"{name}_{gltf_material}"
        v = vertices[used]
        skin = ET.SubElement(deformable, "skin", name=material, material=material,
                             vertex=numbers(v), face=numbers(faces))
        look = named.get(gltf_material.replace(".", "_"))
        if isinstance(look, Fur) and look.span_m is None:
            skin.set("texcoord", numbers(s.uv[used]))
        elif isinstance(look, Fur):
            normal = np.zeros_like(v)
            p = v[faces]
            n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
            for k in range(3):
                np.add.at(normal, faces[:, k], n)
            # _texture_obj's planes for the Y-up mesh, in Z-up axes.
            planes = np.array([[1, 2], [0, 2], [1, 0]])
            uv = np.take_along_axis(v, planes[np.abs(normal).argmax(1)], axis=1)
            skin.set("texcoord", numbers(uv / look.span_m))
        for k, body in enumerate(bodies):
            ids = np.flatnonzero(weights[used, k] > 0)
            if len(ids):
                ET.SubElement(skin, "bone", body=body, bindpos=numbers(binds[k][:3]),
                              bindquat=numbers(binds[k][3:]), vertid=numbers(ids),
                              vertweight=numbers(weights[used[ids], k]))
    static_xml = config.generated_mjcf(animal)
    xml = static_xml.with_name(f"{name}_skin.xml")
    tree = ET.ElementTree(root)
    ET.indent(tree)
    tree.write(xml)

    clips = {}
    for clip in s.clips:
        frames = [s.bone_poses(clip, t) for t in s.times(clip)]
        clips[clip] = np.stack([
            np.c_[[f[j][:3, 3] for f in frames], hulls._quats([f[j][:3, :3] for f in frames])]
            for j in joints
        ], axis=1).astype(np.float32)
    np.savez_compressed(
        xml.with_suffix(".npz"), bodies=np.array(bodies),
        loops=np.array([stored["loops"][c] for c in clips]), clips=np.array(list(clips)),
        **{f"clip_{c}": p for c, p in clips.items()},
        **{f"times_{c}": s.times(c).astype(np.float32) for c in clips},
    )
    _log(f"skin -> {xml.name}, {xml.with_suffix('.npz').name} ({len(joints)} bones, "
         f"{len(clips)} clips)")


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
    obj = config.generated_obj(animal)
    if "obj" in animal.source.formats:
        if animal.name in _fixups():
            raise RuntimeError(f"{animal.name}: blender/fixups.py corrects Blender imports, "
                               "not a vendored OBJ")
        _smooth_obj(_ensure_vendored(animal, "obj", source_override), obj)
    else:
        _blender("export_obj.py", animated, obj, animal)
        _smooth_obj(obj, obj)
    _log(f"obj  -> {obj.name} (smooth normals)")

    meta = _write_metadata(animal, obj, meta_path)
    scale = meta["scale_to_meters"]
    _texture_obj(obj, animal, scale)
    _to_glb(animal, animated, glb, scale)
    from . import hulls

    _log(f"hulls -> {_rel(hulls.write(animal))} (trunk, per clip)")

    if "esmini" in platforms:
        if docker_available():
            _osgconv(obj, osgb, scale)
        else:
            _log("docker unavailable; skipping .osgb (run `animasim convert` on a docker host)")

    if "mujoco" in platforms:
        _obj_to_mjcf(obj, config.generated_mjcf(animal), meta["scale_to_meters"])
        _add_collider(animal)
        _add_skin(animal)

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
        # The USD's flat variant is the import itself, so Isaac imports the source's normals.
        config.isaac_flat_glb(animal).parent.mkdir(parents=True, exist_ok=True)
        _to_glb(animal, animated, config.isaac_flat_glb(animal), scale, smooth=False)
        _log(
            "USD: run `platforms/isaacsim/run.sh convert` (Isaac container) to import "
            f"{_rel(config.isaac_flat_glb(animal))} -> USD (preserves all "
            f"{animal.clip_count} clips)."
        )

    _log(f"done: {_rel(config.GENERATED_DIR)} ({animal.name})")
    return meta
