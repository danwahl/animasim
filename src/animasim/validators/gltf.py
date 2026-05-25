"""Validate glTF/GLB animation fidelity."""

from __future__ import annotations

from pathlib import Path

from ..config import Animal, generated_glb


def glb_animation_names(glb_path: Path) -> list[str]:
    from pygltflib import GLTF2

    gltf = GLTF2().load(str(glb_path))
    return [a.name for a in (gltf.animations or [])]


def validate_glb_clips(animal: Animal) -> tuple[bool, str]:
    """Assert the animal's glb retains every source animation clip."""
    glb = generated_glb(animal)
    if not glb.exists():
        return False, f"glb missing: {glb} (run `animasim convert {animal.name}`)"
    names = glb_animation_names(glb)
    if len(names) != animal.clip_count:
        return False, f"glb has {len(names)} clips, expected {animal.clip_count}: {names}"
    return True, f"glb: {len(names)} animation clips preserved"
