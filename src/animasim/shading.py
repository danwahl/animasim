"""Shading variants for the UsdSkel animals: flat, smooth and textured.

The converted mesh is flat-shaded: Isaac imports platforms/isaacsim/out/<animal>_flat.glb,
which keeps the source's normals. This module writes two more props files beside it and puts
all three behind a ``shading`` variant set on the animal's root prim, defaulting to textured:

  flat      the converted props, as the importer wrote them
  smooth    corners that share a position and skin weights are welded, and each gets the
            area-weighted normal of the faces around it within CREASE_DEG of its own face, so
            bodies are smooth and hooves, horns and antlers keep their edges. Every material
            becomes non-metallic at ROUGHNESS.
  textured  smooth plus a surface suited to the animal (TEXTURES): a fur or fleece texture
            scaled to the species' hair length, or a gloss. Animals without an entry have no
            textured variant.

Welding moves no corner and changes no skin weight, so every variant deforms identically
(validators.usd.validate_usd_shading checks this). Fur UVs are box-projected from the skinned
pose in metres, where the body runs along +Z, so strands run head to tail. The tile's size is
the hair length over the fraction of a tile one strand of the texture spans (docs/fur.md).

Run after the Isaac import: ``animasim shade <animal>`` (``run.sh convert`` does this).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import config

CREASE_DEG = 80.0  # low-poly limbs are ~6-sided (60 degrees between faces); hoof soles are 90
ROUGHNESS = 0.9
SHEEN = 0.5
# Fraction of a texture tile one hair (or fleece lock) spans; see docs/fur.md.
STRAND_FRACTION = {"mean": 0.25, "longest": 0.39, "staple": 0.05}
# Exemplar tiles per side of each detail texture (scripts/tile_blend.py), so one UV unit spans
# this many tiles.
TEXTURE_TILES = 4
VARIANTS = ("flat", "smooth", "textured")
MATERIALS_DIR = config.GENERATED_DIR / "usd" / "materials"
TEXTURES_DIR = config.GENERATED_DIR / "textures"  # shared by every platform's textured assets


@dataclass(frozen=True)
class Fur:
    materials: tuple[str, ...]
    hair_mm: float
    kind: str  # the STRAND_FRACTION key: the statistic the hair length source reports
    texture: str = "fur_detail.png"

    @property
    def span_m(self) -> float:
        """Metres one UV unit covers: TEXTURE_TILES exemplar tiles, each the hair length over the
        fraction of a tile one strand spans."""
        return TEXTURE_TILES * self.hair_mm / 1000 / STRAND_FRACTION[self.kind]


@dataclass(frozen=True)
class Gloss:
    materials: tuple[str, ...]
    roughness: float


# Summer coats; sources in docs/fur.md.
TEXTURES: dict[str, Fur | Gloss] = {
    "rat": Fur(("Grey",), 25, "longest"),
    "fox": Fur(("Main", "Main_Light", "Grey"), 60, "longest"),
    "wolf": Fur(("Main", "Main_Light"), 56, "longest"),
    "husky": Fur(("Material", "Material_001"), 56, "longest"),
    "shibainu": Fur(("Main", "Main_Light"), 45, "mean"),
    "deer": Fur(("Main", "Main_Light", "Main_Dark", "Eye_Lighter"), 20, "mean"),
    "stag": Fur(("Material", "Material_003"), 30, "mean"),
    "horse": Fur(("Main", "Main_Light", "Main_Dark", "Hair"), 12, "mean"),
    "horse_white": Fur(("Main", "Main_Light", "Hair"), 12, "mean"),
    "donkey": Fur(("Main", "Main_Light", "Main_Dark", "Hair"), 19, "mean"),
    "cow": Fur(("Main", "Main_Light"), 20, "longest"),
    "bull": Fur(("Main", "Main_Light"), 20, "longest"),
    "alpaca": Fur(("Main", "Main_Light", "Main_Dark"), 70, "staple", "fleece_detail.png"),
    "spider": Gloss(("Material", "Material_001"), 0.25),  # a black widow's shiny abdomen
}


def skinned_points(stage) -> dict:
    """{mesh path: skinned points in metres, world frame} at the default time."""
    from pxr import Usd, UsdGeom, UsdSkel, Vt

    out, cache, t = {}, UsdSkel.Cache(), Usd.TimeCode.Default()
    mpu = UsdGeom.GetStageMetersPerUnit(stage)
    for root in (UsdSkel.Root(p) for p in stage.Traverse() if p.IsA(UsdSkel.Root)):
        cache.Populate(root, Usd.TraverseInstanceProxies())
        for binding in cache.ComputeSkelBindings(root, Usd.TraverseInstanceProxies()):
            skel = binding.GetSkeleton()
            xforms = cache.GetSkelQuery(skel).ComputeSkinningTransforms(t)
            world = np.array(skel.ComputeLocalToWorldTransform(t))  # skinned points are skel-space
            for target in binding.GetSkinningTargets():
                pts = Vt.Vec3fArray(UsdGeom.Mesh(target.GetPrim()).GetPointsAttr().Get())
                if not target.ComputeSkinnedPoints(xforms, pts, t):
                    raise RuntimeError(f"{target.GetPrim().GetPath()}: skinning failed")
                p = np.array(pts, dtype=np.float64)
                out[target.GetPrim().GetPath()] = (p @ world[:3, :3] + world[3, :3]) * mpu
    return out


def crease_normals(points: np.ndarray, tris: np.ndarray, crease_deg: float) -> np.ndarray:
    """Per-corner normals: the area-weighted sum of the faces sharing the corner's position that
    lie within crease_deg of the corner's own face."""
    p = points[tris]
    fn = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])  # length is twice the area
    fu = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-20)
    cos = np.cos(np.radians(crease_deg))
    _, pos_id = np.unique(np.round(points, 6), axis=0, return_inverse=True)
    corner_pos = pos_id.reshape(-1)[tris.reshape(-1)]
    corner_face = np.repeat(np.arange(len(tris)), 3)
    order = np.argsort(corner_pos, kind="stable")
    bounds = np.flatnonzero(np.diff(corner_pos[order])) + 1
    normals = np.zeros((len(corner_pos), 3))
    for group in np.split(order, bounds):
        faces = corner_face[group]
        near = fu[faces] @ fu[faces].T >= cos  # (corner, face) pairs within the crease angle
        normals[group] = near @ fn[faces]
    return normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-20)


def box_uvs(posed: np.ndarray, tris: np.ndarray, span_m: float) -> np.ndarray:
    """Face-varying UVs: each face projects its posed corners onto its dominant axis plane."""
    p = posed[tris]
    axis = np.abs(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])).argmax(axis=1)
    planes = np.array([[2, 1], [2, 0], [0, 1]])  # X faces -> (z, y), Y -> (z, x), Z -> (x, y)
    uv = np.take_along_axis(p, planes[axis][:, None, :].repeat(3, axis=1), axis=2)
    return (uv / span_m).reshape(-1, 2)


def smooth_mesh(mesh, posed: np.ndarray | None) -> np.ndarray | None:
    """Weld and crease-shade one triangle mesh in place; return its welded skinned points."""
    from pxr import UsdGeom, Vt

    counts = np.array(mesh.GetFaceVertexCountsAttr().Get())
    assert (counts == 3).all(), f"{mesh.GetPath()}: triangles only"
    points = np.array(mesh.GetPointsAttr().Get(), dtype=np.float64)
    tris = np.array(mesh.GetFaceVertexIndicesAttr().Get(), dtype=np.int64).reshape(-1, 3)
    corner_pt = tris.reshape(-1)
    normals = crease_normals(points, tris, CREASE_DEG)

    vertex_pvs = [pv for pv in UsdGeom.PrimvarsAPI(mesh).GetPrimvars()
                  if pv.GetInterpolation() in (UsdGeom.Tokens.vertex, UsdGeom.Tokens.varying)
                  and pv.Get() is not None]
    values = {pv.GetPrimvarName(): np.array(pv.Get()).reshape(len(points), -1) for pv in vertex_pvs}
    key = np.concatenate([np.round(points[corner_pt], 5), np.round(normals, 3)]
                         + [np.round(v[corner_pt], 4) for v in values.values()], axis=1)
    _, first, remap = np.unique(key, axis=0, return_index=True, return_inverse=True)
    src = corner_pt[first]  # the original point behind each welded point

    mesh.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(points[src].astype(np.float32)))
    mesh.GetFaceVertexIndicesAttr().Set(Vt.IntArray.FromNumpy(remap.reshape(-1).astype(np.int32)))
    mesh.GetNormalsAttr().Set(Vt.Vec3fArray.FromNumpy(normals[first].astype(np.float32)))
    mesh.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
    for pv in vertex_pvs:
        v = values[pv.GetPrimvarName()][src]
        scalar = isinstance(pv.Get()[0], (int, float))  # Int/FloatArray rather than Vec3fArray
        pv.Set(type(pv.Get()).FromNumpy(v.reshape(-1) if scalar else v))
    return None if posed is None else posed[src]


def _shaders(stage, materials: tuple[str, ...]) -> list:
    from pxr import UsdShade

    found = [UsdShade.Shader(p) for p in stage.Traverse()
             if p.IsA(UsdShade.Shader) and p.GetParent().GetName() in materials]
    missing = set(materials) - {s.GetPrim().GetParent().GetName() for s in found}
    assert not missing, f"materials not in the asset: {sorted(missing)}"
    return found


def _set_finish(stage, roughness: float, materials: tuple[str, ...] | None = None) -> None:
    """Non-metallic at `roughness`, on the named glTF materials (all of them by default)."""
    from pxr import Sdf, UsdShade

    shaders = (_shaders(stage, materials) if materials else
               [UsdShade.Shader(p) for p in stage.Traverse() if p.IsA(UsdShade.Shader)])
    for shader in shaders:
        if shader.GetInput("base_color_factor"):
            shader.CreateInput("metallic_factor", Sdf.ValueTypeNames.Float).Set(0.0)
            shader.CreateInput("roughness_factor", Sdf.ValueTypeNames.Float).Set(roughness)


def _set_fur(stage, fur: Fur, props_dir: Path) -> None:
    """Swap the named materials' shaders for the fur MDL, keeping each base colour."""
    import os

    from pxr import Gf, Sdf

    mdl = Path(os.path.relpath(MATERIALS_DIR / "fur.mdl", props_dir)).as_posix()
    texture = Path(os.path.relpath(TEXTURES_DIR / fur.texture, props_dir)).as_posix()
    for shader in _shaders(stage, fur.materials):
        prim = shader.GetPrim()
        base = Gf.Vec3f(*shader.GetInput("base_color_factor").Get()[:3])
        for attr in [a for a in prim.GetAttributes() if a.GetName().startswith("inputs:")]:
            prim.RemoveProperty(attr.GetName())
        shader.SetSourceAsset(Sdf.AssetPath(mdl), "mdl")
        shader.SetSourceAssetSubIdentifier("Fur", "mdl")
        shader.CreateInput("base_color", Sdf.ValueTypeNames.Color3f).Set(base)
        detail = shader.CreateInput("detail_texture", Sdf.ValueTypeNames.Asset)
        detail.Set(Sdf.AssetPath(texture))
        detail.GetAttr().SetColorSpace("raw")
        shader.CreateInput("retro_weight", Sdf.ValueTypeNames.Float).Set(SHEEN)
        shader.CreateInput("retro_color", Sdf.ValueTypeNames.Color3f).Set(base)  # coat's own colour


def props_path(animal: config.Animal, variant: str) -> Path:
    stem = "props" if variant == "flat" else variant
    return config.generated_usd(animal).parent / "props" / f"{animal.name}_{stem}.usd"


def _write_variant(animal: config.Animal, variant: str) -> None:
    from pxr import Sdf, Usd, UsdGeom, Vt

    stage = Usd.Stage.Open(Usd.Stage.Open(str(props_path(animal, "flat"))).Flatten())
    posed = skinned_points(stage)
    texture = TEXTURES.get(animal.name) if variant == "textured" else None
    for mesh in [UsdGeom.Mesh(p) for p in stage.Traverse() if p.IsA(UsdGeom.Mesh)]:
        welded = smooth_mesh(mesh, posed.get(mesh.GetPath()))
        if isinstance(texture, Fur) and welded is not None:
            tris = np.array(mesh.GetFaceVertexIndicesAttr().Get()).reshape(-1, 3)
            st = UsdGeom.PrimvarsAPI(mesh).CreatePrimvar(
                "st", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.faceVarying)
            uv = box_uvs(welded, tris, texture.span_m)
            st.Set(Vt.Vec2fArray.FromNumpy(uv.astype(np.float32)))
    _set_finish(stage, ROUGHNESS)
    if isinstance(texture, Fur):
        _set_fur(stage, texture, props_path(animal, variant).parent)
    elif isinstance(texture, Gloss):
        _set_finish(stage, texture.roughness, texture.materials)
    stage.GetRootLayer().documentation = ""  # Flatten records the absolute source path
    stage.GetRootLayer().Export(str(props_path(animal, variant)))


def _add_variant_set(animal: config.Animal, variants: list[str]) -> None:
    """Move the props reference on the root prim into a `shading` variant set."""
    from pxr import Sdf, Usd

    stage = Usd.Stage.Open(str(config.generated_usd(animal)))
    prim = stage.GetDefaultPrim()
    root_dir = config.generated_usd(animal).parent
    rel = {v: "./" + props_path(animal, v).relative_to(root_dir).as_posix() for v in variants}
    spec = stage.GetRootLayer().GetPrimAtPath(prim.GetPath())
    flat = Sdf.Reference(rel["flat"])
    for items in (spec.referenceList.prependedItems, spec.referenceList.deletedItems):
        if flat in items:  # drop it from the list; RemoveReference would author a delete
            items.remove(flat)
            break
    else:
        if "shading" not in spec.variantSets:
            raise RuntimeError(f"{animal.name}: root layer does not reference {rel['flat']}")
    if "shading" in spec.variantSets:  # a re-run: rebuild the set from scratch
        names = spec.variantSetNameList
        for items in (names.prependedItems, names.appendedItems):
            if "shading" in items:
                items.remove("shading")
        del spec.variantSets["shading"]
    # Listed after animation_track, so the clip selection stays stronger than the props.
    shading = prim.GetVariantSets().AddVariantSet("shading")
    for v in variants:
        shading.AddVariant(v)
        shading.SetVariantSelection(v)
        with shading.GetVariantEditContext():
            prim.GetReferences().AddReference(rel[v])
    shading.SetVariantSelection(variants[-1])  # the most detailed look the animal has
    stage.GetRootLayer().Save()


def shade(animal: config.Animal) -> list[str]:
    """Write the smooth and textured props and the root's shading variant set. Returns the
    variants written."""
    variants = ["flat", "smooth"] + (["textured"] if animal.name in TEXTURES else [])
    for v in variants[1:]:
        _write_variant(animal, v)
    _add_variant_set(animal, variants)
    return variants
