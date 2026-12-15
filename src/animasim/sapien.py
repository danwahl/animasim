"""SAPIEN helpers for the URDF models (``get_urdf``).

SAPIEN draws a material's texture in place of its base colour, not multiplied by it, so a URDF
can carry the coat colour or the fur texture but not both. ``fur`` restores the texture after
loading, tinted per material as the MJCF draws it::

    loader = scene.create_urdf_loader()
    loader.fix_root_link = False
    _, (builder,), _ = loader.parse(str(get_urdf("deer")))
    deer = builder.build(name="deer")
    fur(deer, "deer")

Needs SAPIEN, and OpenCV, which SAPIEN installs.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import numpy as np

from .assets import get_mjcf


def fur(entity, animal: str, size: int | None = 1024) -> None:
    """Give a loaded URDF animal's furred materials their fur: the MJCF material's colour (twice
    the coat's) times the greyscale fur texture (mean 0.5), as MuJoCo draws it, one tinted copy
    per material. ``size`` is its side in pixels; ``None`` keeps the texture's own, 4096, at
    about 85 MB of GPU memory per material, against 5 MB at 1024."""
    import cv2
    import sapien

    mjcf = get_mjcf(animal)
    root = ET.parse(mjcf).getroot()
    files = {t.get("name"): mjcf.parent / t.get("file") for t in root.iter("texture")}
    materials = {m.get("name"): m for m in root.iter("material")}
    geoms = root.findall(".//geom[@class='visual']")  # the URDF's visuals, in order
    shapes = entity.find_component_by_type(sapien.render.RenderBodyComponent).render_shapes
    greys = {}
    for shape, geom in zip(shapes, geoms, strict=True):
        material = materials[geom.get("material")]
        name = material.get("texture")
        if name is None:
            continue
        if name not in greys:
            grey = cv2.imread(str(files[name]), cv2.IMREAD_GRAYSCALE)
            if size is not None and grey.shape != (size, size):
                grey = cv2.resize(grey, (size, size), interpolation=cv2.INTER_AREA)
            greys[name] = grey
        grey = greys[name]
        tint = np.array(material.get("rgba").split(), np.float32)[:3] / 255
        rgba = np.empty((*grey.shape, 4), np.uint8)
        rgba[..., :3] = np.minimum(grey[..., None] * tint, 1.0) * 255 + 0.5
        rgba[..., 3] = 255
        # Linear, as SAPIEN reads the URDF's colour: each coat keeps its colour on average.
        texture = sapien.render.RenderTexture2D(
            rgba, "R8G8B8A8Unorm", mipmap_levels=int(np.log2(grey.shape[0])) + 1, srgb=False
        )
        for part in shape.parts:
            part.material.base_color_texture = texture
