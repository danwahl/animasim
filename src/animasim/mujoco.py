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

from .clips import Clips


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


class Animation(Clips):
    """An animal's clips, for its animated MJCF loaded in ``model`` (alone or merged into a
    scene, its body names unchanged)."""

    def __init__(self, model, animal: str):
        import mujoco

        super().__init__(animal)
        self.mocap = np.array(
            [
                model.body(mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, b)).mocapid[0]
                for b in self.bodies
            ]
        )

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
