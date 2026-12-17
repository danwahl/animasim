"""MuJoCo helpers for the animated MJCF (``get_mjcf(animal, skinned=True)``): its mesh is
skinned to one mocap body per bone, and ``Animation`` poses those bodies through a clip::

    model = mujoco.MjModel.from_xml_path(str(get_mjcf("rat", skinned=True)))
    data = mujoco.MjData(model)
    rat = Animation(model, "rat")
    rat.apply(data, "Walk", t=0.5, pos=(0, 0, 0))
    mujoco.mj_forward(model, data)

The clips play in place; move ``pos`` to walk. Trunk bones carry the animal's hulls (geom
group 3), which push other bodies as the clip moves them.
"""

from __future__ import annotations

import numpy as np

from .assets import get_mjcf


def _qmul(a, b):
    w1, x1, y1, z1 = np.moveaxis(a, -1, 0)
    w2, x2, y2, z2 = np.moveaxis(b, -1, 0)
    return np.stack(
        [
            w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
            w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
            w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
        ],
        axis=-1,
    )


def _rotate(q, v):
    """v rotated by unit quaternion q (w, x, y, z)."""
    u, w = q[1:], q[0]
    return v + 2 * np.cross(u, np.cross(u, v) + w * v)  # v: (..., 3)


class Animation:
    """An animal's clips, for its animated MJCF loaded in ``model`` (alone or merged into a
    scene, its body names unchanged)."""

    def __init__(self, model, animal: str):
        import mujoco

        with np.load(get_mjcf(animal, skinned=True).with_suffix(".npz")) as f:
            names = [str(c) for c in f["clips"]]
            self.loops = dict(zip(names, f["loops"].astype(float), strict=True))
            self.frames = {c: f[f"clip_{c}"].astype(float) for c in names}
            self.times = {c: f[f"times_{c}"].astype(float) for c in names}
            bodies = [str(b) for b in f["bodies"]]
        self.mocap = np.array(
            [
                model.body(mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, b)).mocapid[0]
                for b in bodies
            ]
        )

    @property
    def clips(self) -> list[str]:
        return list(self.frames)

    def duration(self, clip: str) -> float:
        return float(self.times[clip][-1])

    def pose(self, clip: str, t: float, loop: bool = True) -> np.ndarray:
        """Each bone's pose (x, y, z, qw, qx, qy, qz) at time t (s) of clip, in the animal's
        frame: looped over ``loops[clip]``, else held at the clip's end."""
        frames, times = self.frames[clip], self.times[clip]
        t = t % self.loops[clip] if loop else min(max(t, 0.0), self.duration(clip))
        if t > times[-1]:  # a loop that runs a frame past the end, back to the first
            a = (t - times[-1]) / (self.loops[clip] - times[-1])
            first = frames[0].copy()
            dot = np.sum(first[:, 3:] * frames[-1][:, 3:], axis=1)
            first[:, 3:] *= np.where(dot < 0, -1.0, 1.0)[:, None]
            p = (1 - a) * frames[-1] + a * first
        else:
            i = min(int(np.searchsorted(times, t, side="right")) - 1, len(times) - 2)
            a = (t - times[i]) / (times[i + 1] - times[i])
            p = (1 - a) * frames[i] + a * frames[i + 1]
        p[:, 3:] /= np.linalg.norm(p[:, 3:], axis=1, keepdims=True)
        return p

    def apply(
        self,
        data,
        clip: str,
        t: float,
        pos=(0.0, 0.0, 0.0),
        quat=(1.0, 0.0, 0.0, 0.0),
        loop: bool = True,
    ) -> None:
        """Set the bones' mocap poses for time t of clip, with the animal at pos and quat
        (w, x, y, z) in the world."""
        p = self.pose(clip, t, loop)
        q = np.asarray(quat, float)
        data.mocap_pos[self.mocap] = np.asarray(pos, float) + _rotate(q, p[:, :3])
        data.mocap_quat[self.mocap] = _qmul(q, p[:, 3:])
