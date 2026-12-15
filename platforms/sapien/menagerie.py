"""Render all 12 AnimaSim animals on a ground plane in a 4x3 grid, as MuJoCo's menagerie.py.

uv run --with sapien --with pillow python platforms/sapien/menagerie.py
"""

from __future__ import annotations

import numpy as np
from run import HERE, add, render, scene

COLUMNS_X = (-1.5, -0.5, +0.5, +1.5)
ROWS = (
    (+2.0, ("horse", "cow", "stag", "deer")),
    (-0.5, ("donkey", "alpaca", "wolf", "husky")),
    (-2.0, ("shibainu", "fox", "rat", "spider")),  # the smallest nearest the camera
)
LOOKAT, DISTANCE, AZIMUTH, ELEVATION = np.array([0.8, -0.8, 0.7]), 5.5, 135.0, -25.0


def main(textured: bool = True) -> None:
    s = scene()
    for y, animals in ROWS:
        for x, animal in zip(COLUMNS_X, animals, strict=True):
            add(s, animal, (x, y, 0.0), textured=textured)
    s.step()
    az, el = np.radians(AZIMUTH), np.radians(ELEVATION)
    forward = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
    render(
        s,
        eye=LOOKAT - DISTANCE * forward,
        target=LOOKAT,
        path=HERE / "out" / f"menagerie{'' if textured else '_plain'}.png",
    )


if __name__ == "__main__":
    import sys

    main(textured="--plain" not in sys.argv)
