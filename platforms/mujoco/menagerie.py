"""Render every AnimaSim animal but the spider, too small to show, on a ground plane in a 4x3 grid.

    uv run python platforms/mujoco/menagerie.py

Composes the per-animal MJCF fragments under ``assets/generated/mjcf/<animal>/`` into a
single scene at render time. The pipeline prefixes every mesh and material name with the
animal's, so fragments merge without clashes.
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from pathlib import Path

from animasim import get_mjcf

HERE = Path(__file__).resolve().parent

CAM_DISTANCE = 5.5
CAM_AZIM_DEG = 135
CAM_ELEV_DEG = -25
CAM_LOOKAT = (0.8, -0.8, 0.7)
IMG_W, IMG_H = 1280, 720

# World-XY grid: four columns at uniform X spacing, three rows at increasing depth.
COLUMNS_X = (-1.5, -0.5, +0.5, +1.5)
ROWS = (
    {"y": +2.0, "animals": ("horse", "cow", "stag", "deer")},
    {"y": -0.5, "animals": ("donkey", "alpaca", "wolf", "husky")},
    {"y": -2.0, "animals": ("shibainu", "fox", "chicken", "rat")},  # smallest nearest the camera
)


def _scene_root() -> ET.Element:
    root = ET.Element("mujoco", model="animasim_menagerie")
    ET.SubElement(root, "compiler", angle="radian", autolimits="true")
    ET.SubElement(root, "option", gravity="0 0 -9.81")

    visual = ET.SubElement(root, "visual")
    ET.SubElement(visual, "headlight", ambient="1.0 1.0 1.0",
                  diffuse="1.0 1.0 1.0", specular="0.1 0.1 0.1")
    ET.SubElement(visual, "global", offwidth=str(IMG_W), offheight=str(IMG_H))

    default = ET.SubElement(root, "default")
    visual_default = ET.SubElement(default, "default", attrib={"class": "visual"})
    ET.SubElement(visual_default, "geom", group="2", type="mesh",
                  contype="0", conaffinity="0")

    asset = ET.SubElement(root, "asset")
    ET.SubElement(asset, "texture", name="sky", type="skybox", builtin="gradient",
                  rgb1="0.65 0.82 1.0", rgb2="0.50 0.75 0.95", width="256", height="256")
    ET.SubElement(asset, "texture", name="grid", type="2d", builtin="checker",
                  rgb1="0.20 0.30 0.20", rgb2="0.25 0.35 0.25",
                  width="512", height="512")
    ET.SubElement(asset, "material", name="grid", texture="grid",
                  texrepeat="10 10", reflectance="0")

    worldbody = ET.SubElement(root, "worldbody")
    # Overhead sun + softer fill from the opposite side, so no animal ends up in shadow.
    ET.SubElement(worldbody, "light", name="sun", pos="0 -3 8", dir="0 0.2 -1",
                  diffuse="1.2 1.2 1.2", ambient="0.2 0.2 0.2")
    ET.SubElement(worldbody, "light", name="fill", pos="-3 3 5", dir="0.3 -0.3 -1",
                  diffuse="0.5 0.5 0.5")
    ET.SubElement(worldbody, "geom", name="floor", type="plane", size="10 10 0.1",
                  material="grid")
    return root


def _add_animal(root: ET.Element, animal: str, x: float, y: float) -> None:
    """Merge one animal's MJCF fragment into the scene at world (x, y, 0)."""
    mjcf = get_mjcf(animal)
    fragment = ET.parse(mjcf).getroot()
    asset = root.find("asset")
    worldbody = root.find("worldbody")

    for mat in fragment.find("asset").findall("material"):
        asset.append(mat)

    for el in fragment.find("asset").findall("mesh") + fragment.find("asset").findall("texture"):
        if el.get("file"):  # the collider's vertices are inline
            el.set("file", str((mjcf.parent / el.get("file")).resolve()))
        asset.append(el)

    body = fragment.find("worldbody/body")
    body.attrib.pop("name", None)

    # Outer wrapper translates the animal; the inner body keeps its mass and collider.
    pose = ET.SubElement(worldbody, "body", name=animal, pos=f"{x:.3f} {y:.3f} 0")
    pose.append(body)


def build_scene_xml() -> str:
    root = _scene_root()
    for row in ROWS:
        for x, animal in zip(COLUMNS_X, row["animals"], strict=True):
            if animal:
                _add_animal(root, animal, x, row["y"])
    return ET.tostring(root, encoding="unicode")


def render(xml: str) -> Path:
    os.environ.setdefault("MUJOCO_GL", "egl")
    import mujoco
    from PIL import Image

    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)

    cam = mujoco.MjvCamera()
    mujoco.mjv_defaultFreeCamera(model, cam)
    cam.distance = CAM_DISTANCE
    cam.azimuth = CAM_AZIM_DEG
    cam.elevation = CAM_ELEV_DEG
    cam.lookat[:] = CAM_LOOKAT

    with mujoco.Renderer(model, height=IMG_H, width=IMG_W) as r:
        r.update_scene(data, cam)
        pixels = r.render()

    out = HERE / "out" / "menagerie.png"
    out.parent.mkdir(exist_ok=True)
    Image.fromarray(pixels).save(out)
    return out


def main() -> None:
    out = render(build_scene_xml())
    print(f"[animasim] wrote {out}")


if __name__ == "__main__":
    main()
