"""Asset validators for AnimaSim."""

from __future__ import annotations

from ..config import Animal, generated_usd
from . import gltf, usd


def validate_animal(animal: Animal) -> bool:
    """Validate the generated artifacts for an animal. Returns True if all checks pass."""
    results = [
        gltf.validate_glb_clips(animal),
        usd.validate_usd_clips(generated_usd(animal), animal.clip_count),
        usd.validate_usd_shading(generated_usd(animal)),
    ]
    ok_all = True
    for ok, msg in results:
        print(("[ok]   " if ok else "[FAIL] ") + msg)
        ok_all = ok_all and ok
    return ok_all
