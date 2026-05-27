"""Render all 12 AnimaSim animals on a ground plane in three rows.

    uv run python platforms/mujoco/menagerie.py

Composes the per-animal MJCF fragments under ``assets/generated/mjcf/<animal>/`` into a
single scene at render time — each fragment is left untouched. Materials inside collide
across fragments (every animal ships a ``Main``, ``Hooves``, ``Eye_White``, ...), so
they're prefixed with the animal name on the way in.
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
MJCF_DIR = REPO / "assets" / "generated" / "mjcf"

CAM_DISTANCE = 5.5
CAM_AZIM_DEG = 135
CAM_ELEV_DEG = -25
CAM_LOOKAT = (0.8, -0.8, 0.7)
IMG_W, IMG_H = 1280, 720

# 4x3 world-XY grid: four columns at uniform X spacing, three rows at increasing depth.
COLUMNS_X = (-1.5, -0.5, +0.5, +1.5)
ROWS = (
    {"y": +2.0, "animals": ("cow", "bull", "horse", "horse_white")},
    {"y":  0.0, "animals": ("alpaca", "stag", "deer", "donkey")},
    {"y": -1.5, "animals": ("wolf", "fox", "husky", "shibainu")},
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
    fragment = ET.parse(MJCF_DIR / animal / f"{animal}.xml").getroot()
    asset = root.find("asset")
    worldbody = root.find("worldbody")

    rename = {}
    for mat in fragment.find("asset").findall("material"):
        old = mat.get("name")
        new = f"{animal}_{old}"
        rename[old] = new
        mat.set("name", new)
        asset.append(mat)

    for mesh in fragment.find("asset").findall("mesh"):
        mesh.set("file", str((MJCF_DIR / animal / mesh.get("file")).resolve()))
        asset.append(mesh)

    body = fragment.find("worldbody/body")
    body.attrib.pop("name", None)
    for geom in body.findall("geom"):
        if (mat := geom.get("material")) in rename:
            geom.set("material", rename[mat])

    # Outer wrapper translates the animal; the inner body keeps its standup euler intact.
    pose = ET.SubElement(worldbody, "body", name=animal, pos=f"{x:.3f} {y:.3f} 0")
    pose.append(body)


def build_scene_xml() -> str:
    root = _scene_root()
    for row in ROWS:
        for x, animal in zip(COLUMNS_X, row["animals"], strict=True):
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
