"""An animal's clips as bone poses, from the npz beside its skinned MJCF
(``get_mjcf(animal, skinned=True)``), with numpy alone. ``animasim.mujoco.Animation`` and
``animasim.sapien.Animation`` pose their animals through it."""

from __future__ import annotations

import numpy as np

from .assets import get_mjcf


class Clips:
    """The animal's clips: per frame, each bone's pose (x, y, z, qw, qx, qy, qz) in the
    animal's frame, for the bones ``bodies`` names."""

    def __init__(self, animal: str):
        with np.load(get_mjcf(animal, skinned=True).with_suffix(".npz")) as f:
            names = [str(c) for c in f["clips"]]
            self.loops = dict(zip(names, f["loops"].astype(float), strict=True))
            self.frames = {c: f[f"clip_{c}"].astype(float) for c in names}
            self.times = {c: f[f"times_{c}"].astype(float) for c in names}
            self.bodies = [str(b) for b in f["bodies"]]

    @property
    def clips(self) -> list[str]:
        return list(self.frames)

    def duration(self, clip: str) -> float:
        return float(self.times[clip][-1])

    def pose(self, clip: str, t: float, loop: bool = True) -> np.ndarray:
        """Each bone's pose at time t (s) of clip: looped over ``loops[clip]``, else held at the
        clip's end."""
        frames, times = self.frames[clip], self.times[clip]
        t = t % self.loops[clip] if loop else min(max(t, 0.0), self.duration(clip))
        if t > times[-1]:  # a loop that runs a frame past the end, back to the first
            return blend(frames[-1], frames[0], (t - times[-1]) / (self.loops[clip] - times[-1]))
        i = min(int(np.searchsorted(times, t, side="right")) - 1, len(times) - 2)
        return blend(frames[i], frames[i + 1], (t - times[i]) / (times[i + 1] - times[i]))


def blend(a: np.ndarray, b: np.ndarray, w: float) -> np.ndarray:
    """Bone poses a blended towards b by weight w: positions linearly, rotations the short way
    round, normalized."""
    q = np.where(np.sum(a[:, 3:] * b[:, 3:], axis=1, keepdims=True) < 0, -b[:, 3:], b[:, 3:])
    p = np.concatenate([(1 - w) * a[:, :3] + w * b[:, :3], (1 - w) * a[:, 3:] + w * q], axis=1)
    p[:, 3:] /= np.linalg.norm(p[:, 3:], axis=1, keepdims=True)
    return p
