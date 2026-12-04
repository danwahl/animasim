"""Bake a seamless texture TILES times an exemplar's side, so its repeat is that much longer.

Tiling and blending (Heitz & Neyret 2018, without the histogram transform): the output is a
torus of square cells, each lattice node draws the exemplar at its own random offset, and every
pixel cross-fades the four nodes around it with bilinear weights. Dividing by the root of the
summed squared weights keeps the exemplar's contrast where patches overlap. Patches are offset,
never rotated, so strands keep their direction.

Usage: python scripts/tile_blend.py EXEMPLAR.png OUT.png [TILES] [CELL_PX]
"""

import sys

import numpy as np
from PIL import Image

TILES = 4  # shading.TEXTURE_TILES: exemplar tiles per side of the output
CELL_PX = 256  # lattice spacing: a quarter of the 1024 px exemplars, a few strands across
SEED = 0


def tile_blend(exemplar: np.ndarray, tiles: int, cell: int, seed: int = SEED) -> np.ndarray:
    n = exemplar.shape[0]
    size = n * tiles
    k = size // cell
    mean = exemplar.mean()
    offsets = np.random.default_rng(seed).integers(0, n, size=(k, k, 2))
    y, x = np.mgrid[0:size, 0:size]
    fy, fx = (y % cell) / cell, (x % cell) / cell
    total, weight_sq = np.zeros((size, size)), np.zeros((size, size))
    for dy in (0, 1):
        for dx in (0, 1):
            w = (fy if dy else 1 - fy) * (fx if dx else 1 - fx)
            off = offsets[(y // cell + dy) % k, (x // cell + dx) % k]
            total += w * (exemplar[(y + off[..., 0]) % n, (x + off[..., 1]) % n] - mean)
            weight_sq += w * w
    out = total / np.sqrt(weight_sq)
    return mean + out * (exemplar.std() / out.std())


def main(src: str, dst: str, tiles: str = str(TILES), cell: str = str(CELL_PX)) -> None:
    exemplar = np.asarray(Image.open(src).convert("L"), dtype=np.float64) / 255
    out = tile_blend(exemplar, int(tiles), int(cell))
    Image.fromarray(np.clip(np.round(out * 255), 0, 255).astype(np.uint8)).save(dst)
    print(f"{dst}: {out.shape[0]} px, mean {out.mean():.3f}, std {out.std():.3f} "
          f"(exemplar {exemplar.mean():.3f}, {exemplar.std():.3f})")


if __name__ == "__main__":
    main(*sys.argv[1:])
