"""Validate USD (UsdSkel) animation fidelity.

A glTF stores many animations in one file; UsdSkel represents each as a separate
``SkelAnimation`` prim. This checks that none were dropped during glb -> USD conversion.
"""

from __future__ import annotations

from pathlib import Path


def usd_skelanimation_count(usd_path: Path) -> int:
    from pxr import Usd, UsdSkel

    stage = Usd.Stage.Open(str(usd_path))
    return sum(1 for prim in stage.Traverse() if prim.IsA(UsdSkel.Animation))


def validate_usd_clips(usd_path: Path, expected: int) -> tuple[bool, str]:
    """Check the USD has one SkelAnimation prim per source clip.

    The USD is produced by the Isaac Sim container (optional), so a missing file is treated
    as a skipped (passing) check rather than a failure.
    """
    if not usd_path.exists():
        return True, "usd: not generated (skipped; run platforms/isaacsim/run.sh convert)"
    found = usd_skelanimation_count(usd_path)
    if found != expected:
        return False, f"usd has {found} SkelAnimation prims, expected {expected}"
    return True, f"usd: {found} SkelAnimation prims preserved"


def _corners(stage) -> dict:
    """Per mesh: corner positions, corner skin influences, and the faces of each subset."""
    import numpy as np
    from pxr import UsdGeom

    out = {}
    for prim in (p for p in stage.Traverse() if p.IsA(UsdGeom.Mesh)):
        mesh = UsdGeom.Mesh(prim)
        idx = np.array(mesh.GetFaceVertexIndicesAttr().Get())
        record = {"points": np.array(mesh.GetPointsAttr().Get())[idx]}
        for name in ("skel:jointIndices", "skel:jointWeights"):
            pv = UsdGeom.PrimvarsAPI(mesh).GetPrimvar(name)
            if pv and pv.Get() is not None:
                record[name] = np.array(pv.Get()).reshape(-1, pv.GetElementSize())[idx]
        record["subsets"] = {s.GetPrim().GetName(): sorted(s.GetIndicesAttr().Get())
                             for s in UsdGeom.Subset.GetAllGeomSubsets(mesh)}
        out[prim.GetPath()] = record
    return out


def validate_usd_shading(usd_path: Path) -> tuple[bool, str]:
    """Check every shading variant deforms like flat: the same corner positions and skin
    influences, and the same faces under each material."""
    import numpy as np
    from pxr import Usd

    if not usd_path.exists():
        return True, "usd shading: not generated (skipped)"
    stage = Usd.Stage.Open(str(usd_path))
    stage.SetEditTarget(stage.GetSessionLayer())  # selections stay off the shared layer
    shading = stage.GetDefaultPrim().GetVariantSet("shading")
    variants = shading.GetVariantNames()
    if not variants:
        return False, "usd has no shading variant set (run `animasim shade`)"
    corners = {}
    for v in variants:
        shading.SetVariantSelection(v)
        corners[v] = _corners(stage)
    if "flat" not in corners:
        return False, "usd shading set has no flat variant"
    flat = corners["flat"]
    for v in variants:
        if corners[v].keys() != flat.keys():
            return False, f"usd shading {v}: different meshes from flat"
        for path, rec in corners[v].items():
            for key, ref in flat[path].items():
                same = rec[key] == ref if key == "subsets" else np.array_equal(rec[key], ref)
                if not same:
                    return False, f"usd shading {v}: {path} {key} differ from flat"
    return True, f"usd shading: {', '.join(variants)} deform identically"
