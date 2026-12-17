"""Render all 12 animals playing a clip in place, in the menagerie's grid, to an MP4.

    uv run python platforms/mujoco/animate.py [clip] [seconds]

Each animal is its animated MJCF (``get_mjcf(animal, skinned=True)``): its mesh skinned to a
mocap body per bone, posed each frame by ``animasim.mujoco.Animation``. An animal without the
clip plays Idle. The animals start at different points in their loops (STAGGER), so they
don't move in step. Needs ffmpeg.
"""

from __future__ import annotations

import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from menagerie import (
    CAM_AZIM_DEG,
    CAM_DISTANCE,
    CAM_ELEV_DEG,
    CAM_LOOKAT,
    COLUMNS_X,
    IMG_H,
    IMG_W,
    ROWS,
    _scene_root,
)

from animasim import get_mjcf

HERE = Path(__file__).resolve().parent
FPS = 30
# The i-th animal starts frac(i * STAGGER) of the way into its loop: the golden-ratio sequence
# spreads the twelve starts evenly. 0 plays them in step.
STAGGER = 0.618


def _add_animal(root: ET.Element, animal: str) -> None:
    """Merge one animal's animated MJCF into the scene; ``Animation`` places it."""
    mjcf = get_mjcf(animal, skinned=True)
    fragment = ET.parse(mjcf).getroot()
    for el in fragment.find("asset"):
        if el.get("file"):
            el.set("file", str((mjcf.parent / el.get("file")).resolve()))
        root.find("asset").append(el)
    for body in fragment.find("worldbody"):
        root.find("worldbody").append(body)
    deformable = root.find("deformable")
    if deformable is None:
        deformable = ET.SubElement(root, "deformable")
    for skin in fragment.find("deformable"):
        deformable.append(skin)


def main(clip: str = "Walk", seconds: float = 4.0) -> Path:
    os.environ.setdefault("MUJOCO_GL", "egl")
    import mujoco

    from animasim.mujoco import Animation

    root = _scene_root()
    places = {}
    for row in ROWS:
        for x, animal in zip(COLUMNS_X, row["animals"], strict=True):
            _add_animal(root, animal)
            places[animal] = (x, row["y"], 0.0)
    model = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    data = mujoco.MjData(model)
    animations = {a: Animation(model, a) for a in places}
    clips = {a: clip if clip in anim.clips else "Idle" for a, anim in animations.items()}
    starts = {a: (i * STAGGER) % 1 * animations[a].loops[clips[a]]
              for i, a in enumerate(animations)}

    cam = mujoco.MjvCamera()
    mujoco.mjv_defaultFreeCamera(model, cam)
    cam.distance, cam.azimuth, cam.elevation = CAM_DISTANCE, CAM_AZIM_DEG, CAM_ELEV_DEG
    cam.lookat[:] = CAM_LOOKAT

    out = HERE / "out" / f"menagerie_{clip.lower()}.mp4"
    out.parent.mkdir(exist_ok=True)
    ffmpeg = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{IMG_W}x{IMG_H}",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "20",
            str(out),
        ],
        stdin=subprocess.PIPE,
    )
    with mujoco.Renderer(model, height=IMG_H, width=IMG_W) as renderer:
        for k in range(int(seconds * FPS)):
            for animal, anim in animations.items():
                anim.apply(data, clips[animal], starts[animal] + k / FPS, pos=places[animal])
            mujoco.mj_forward(model, data)
            renderer.update_scene(data, cam)
            ffmpeg.stdin.write(renderer.render().tobytes())
    ffmpeg.stdin.close()
    ffmpeg.wait()
    print(f"[animasim] wrote {out}")
    return out


if __name__ == "__main__":
    main(*sys.argv[1:2], *map(float, sys.argv[2:3]))
