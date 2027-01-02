"""Make feather_detail.png, the grey feather texture (docs/fur.md), from the colour and ambient
occlusion maps of a feather material whose tips point down: grey, turned so the tips point
towards -u (the tail), with a mean of MEAN.

    uv run python scripts/feathers.py BASE.png AO.png assets/generated/textures/feather_detail.png
"""

import sys

import numpy as np
from PIL import Image

MEAN = 0.8  # light, so that a white coat stays white: colours are multiplied by up to 1 / MEAN
SPREAD = 0.055  # standard deviation
LINE = 1.2  # the darkest a line between feathers gets, in standard deviations of the source


def main(base: str, occlusion: str, dst: str) -> None:
    grey = [np.asarray(Image.open(p).convert("L"), dtype=np.float64) / 255
            for p in (base, occlusion)]
    detail = grey[0] / grey[0].mean() * grey[1]
    detail = np.rot90(detail, -1)
    detail = (detail - detail.mean()) / detail.std()
    detail = np.where(detail < 0, LINE * np.tanh(detail / LINE), detail)
    out = detail
    for _ in range(8):  # clipping moves the mean and spread, so settle on both
        out = np.clip(MEAN + (out - out.mean()) * SPREAD / out.std(), 0, 1)
    Image.fromarray(np.round(out * 255).astype(np.uint8)).save(dst)
    print(f"{dst}: {out.shape[0]} px, mean {out.mean():.3f}, std {out.std():.3f}")


if __name__ == "__main__":
    main(*sys.argv[1:])
