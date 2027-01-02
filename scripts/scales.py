"""Draw scale_detail.png, the grey texture of a bird's legs (docs/fur.md), tileable. It wraps once
round the leg: v 0 is the back, with small scales, and v 0.5 the front, with two rows of broad
plates, which overlap towards -u (the claws).

    uv run python scripts/scales.py assets/generated/textures/scale_detail.png
"""

import sys

import numpy as np
from PIL import Image

SIZE = 1024
PLATES = 8  # along one repeat, in each row
MEAN, SPREAD = 0.8, 0.06  # as scripts/feathers.py


def sites(rng: np.random.Generator) -> np.ndarray:
    """The centre (u, v) of each scale."""
    out = [(i + 0.5 * k, v) for k, v in enumerate((0.40, 0.60)) for i in range(PLATES)]
    small = PLATES * 2
    out += [((i + 0.5 * (k % 2)) / 2, v) for k, v in enumerate((0.75, 0.835, 0.92, 0.005, 0.09,
                                                               0.175, 0.26)) for i in range(small)]
    out = np.array(out) / (PLATES, 1)
    return (out + rng.normal(0, 1, out.shape) * (0.013, 0.010)) % 1


def draw(rng: np.random.Generator) -> np.ndarray:
    centres = sites(rng)
    tone = rng.normal(0, 0.13, len(centres))
    depth = rng.uniform(0.15, 0.75, len(centres))  # of the groove around each scale
    x = (np.arange(SIZE) + 0.5) / SIZE
    near = np.full((3, SIZE, SIZE), np.inf)  # the least distance, the next, and the offset in u
    which = np.zeros((SIZE, SIZE), dtype=int)
    for k, (cu, cv) in enumerate(centres):
        du, dv = (x - cu + 0.5) % 1 - 0.5, (x - cv + 0.5) % 1 - 0.5
        d = np.hypot(du[None, :], dv[:, None])
        first = d < near[0]
        near[1] = np.where(first, near[0], np.minimum(near[1], d))
        near[2] = np.where(first, du[None, :], near[2])
        near[0] = np.where(first, d, near[0])
        which[first] = k
    gap = near[1] - near[0]  # 0 on the line between two scales
    groove = depth[which] * np.exp(-(gap / 0.014) ** 2)
    dome = np.clip(gap / 0.06, 0, 1) ** 0.5
    overlap = -near[2] * PLATES  # lightest at the free edge, towards the claws
    return 0.25 * dome - groove + 0.16 * overlap + tone[which]


def main(dst: str) -> None:
    out = draw(np.random.default_rng(0))
    for _ in range(8):  # clipping moves the mean and spread, so settle on both
        out = np.clip(MEAN + (out - out.mean()) * SPREAD / out.std(), 0, 1)
    Image.fromarray(np.round(out[::-1] * 255).astype(np.uint8)).save(dst)  # v runs up the image
    print(f"{dst}: {SIZE} px, mean {out.mean():.3f}, std {out.std():.3f}")


if __name__ == "__main__":
    main(*sys.argv[1:])
