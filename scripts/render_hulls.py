"""Render an animal's clips with its per-bone trunk hulls, as a visual check.

    uv run --extra pipeline --with matplotlib python scripts/render_hulls.py rat [out.mp4]

Each clip plays at its own rate, skinned from the generated glb, with each trunk bone's stored
hull carried by its stored pose (one colour per bone) inside the faint mesh. Side, front
and top views.
"""

import subprocess
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from scipy.spatial import ConvexHull

from animasim import config, hulls

FPS = hulls.FPS
LIGHT = np.array([0.4, -0.5, 0.8]) / np.linalg.norm([0.4, -0.5, 0.8])
VIEWS = (("side", 10, 0), ("front", 10, -90), ("top", 89, 0))
W, H = 1440, 480


def shade(tris, base):
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    return np.clip(np.outer(0.45 + 0.55 * np.abs(n @ LIGHT), base), 0, 1)


def draw(fig, verts, faces, shapes, colours, title, lim):
    fig.clf()
    fig.suptitle(title, fontsize=11)
    # One collection, so the mesh's faces and the hulls' sort together by depth.
    mesh = verts[faces] * 100
    polys, fill = [mesh], [np.c_[shade(mesh, [0.55, 0.52, 0.5]), np.full(len(mesh), 0.08)]]
    for bone, vs in shapes.items():
        for v in vs:
            tris = v[ConvexHull(v).simplices] * 100
            polys.append(tris)
            fill.append(np.c_[shade(tris, colours[bone]), np.full(len(tris), 0.9)])
    polys, fill = np.vstack(polys), np.vstack(fill)
    for k, (name, elev, azim) in enumerate(VIEWS):
        ax = fig.add_subplot(1, len(VIEWS), k + 1, projection="3d")
        ax.add_collection3d(Poly3DCollection(polys, facecolors=fill, linewidths=0))
        ax.set(xlim=lim[0], ylim=lim[1], zlim=lim[2], title=name)
        ax.set_box_aspect(np.ptp(lim, axis=1), zoom=1.3)
        ax.view_init(elev, azim)
        ax.set_axis_off()


def main(animal, out=None):
    skin = hulls.skin(config.get(animal))
    stored = hulls.load(config.get(animal))
    bones = stored["bones"]
    cmap = plt.get_cmap("tab20")
    colours = {b: cmap(i % 20)[:3] for i, b in enumerate(bones)}
    clips = {c: skin.frames(c) for c in skin.clips}
    pts = np.vstack([np.vstack(f) for f in clips.values()]) * 100
    lim = np.stack([pts.min(0) - 1, pts.max(0) + 1], axis=1)
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100, layout="tight")
    out = out or f"{animal}-hulls.mp4"
    ff = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-s",
            f"{W}x{H}",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-pix_fmt",
            "yuv420p",
            "-vcodec",
            "libx264",
            out,
        ],
        stdin=subprocess.PIPE,
    )
    for clip, frames in clips.items():
        poses = stored["poses"][clip]
        for k, verts in enumerate(frames):
            shapes = hulls.posed(bones, {b: hulls.pose_matrix(p[k]) for b, p in poses.items()})
            draw(fig, verts, skin.faces, shapes, colours, f"{animal} · {clip}", lim)
            fig.canvas.draw()
            ff.stdin.write(fig.canvas.buffer_rgba().tobytes())
    ff.stdin.close()
    ff.wait()
    print(out)


if __name__ == "__main__":
    main(*sys.argv[1:])
