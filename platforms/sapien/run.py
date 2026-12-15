"""Load the deer URDF into a SAPIEN scene, let it settle on the ground, and render a frame.

    uv run --with sapien python platforms/sapien/run.py

Rendering needs a Vulkan GPU.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from animasim import get_urdf
from animasim.sapien import fur

HERE = Path(__file__).resolve().parent
SIZE = (1280, 720)


def scene():
    """A lit scene with a ground plane."""
    import sapien

    s = sapien.Scene()
    s.set_timestep(1 / 240)
    ground = sapien.render.RenderMaterial(base_color=[0.22, 0.32, 0.22, 1])
    s.add_ground(0, render_material=ground, render_half_size=[10, 10])
    s.set_ambient_light([0.5, 0.5, 0.5])
    s.add_directional_light([0.3, -0.4, -1], [1.2, 1.2, 1.2], shadow=True)
    return s


def add(s, animal: str, xyz=(0.0, 0.0, 0.0), fur_size: int | None = None, textured=True):
    """The animal as a dynamic rigid body at xyz: its URDF's meshes, mass and collider, and
    with ``textured`` its fur at ``fur_size`` pixels (``None``: full resolution)."""
    import sapien

    loader = s.create_urdf_loader()
    loader.fix_root_link = False  # the default pins a URDF's root to the world
    _, (builder,), _ = loader.parse(str(get_urdf(animal)))
    builder.initial_pose = sapien.Pose(list(xyz))
    entity = builder.build(name=animal)
    if textured:
        fur(entity, animal, fur_size)
    return entity


def render(s, eye, target, path: Path) -> Path:
    """Write a frame seen from eye towards target."""
    import sapien
    from PIL import Image

    forward = np.subtract(target, eye) / np.linalg.norm(np.subtract(target, eye))
    left = np.cross([0, 0, 1], forward)
    left /= np.linalg.norm(left)
    pose = np.eye(4)
    pose[:3, :3] = np.column_stack([forward, left, np.cross(forward, left)])
    pose[:3, 3] = eye
    camera = s.add_camera("camera", *SIZE, np.deg2rad(40), 0.05, 100)
    camera.entity.set_pose(sapien.Pose(pose))
    s.update_render()
    camera.take_picture()
    rgb = (np.clip(camera.get_picture("Color")[..., :3], 0, 1) * 255).astype(np.uint8)
    path.parent.mkdir(exist_ok=True)
    Image.fromarray(rgb).save(path)
    print(f"[animasim] wrote {path}")
    return path


def main() -> Path:
    s = scene()
    add(s, "deer", (0, 0, 0.05))
    for _ in range(240):
        s.step()
    return render(s, eye=(3.0, 2.5, 1.5), target=(0, 0, 0.7), path=HERE / "out" / "deer.png")


if __name__ == "__main__":
    main()
