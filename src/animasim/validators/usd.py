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
