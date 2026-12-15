"""Cases that check an injury adapter in one simulator against the scorer's thresholds.

Each case is a primitive scaled to the animal's thresholds, so one table covers every animal:

- ``stand``: the animal rests on the ground. Nothing injures it and it reads no crush.
- ``drop``: a cube falls onto its back at ``SPEED``, carrying ``factor`` times ``impact_j``.
- ``press``: a plate pushes it onto the ground with ``factor`` times ``clamp_n``.
- ``pin``: two plates squeeze its sides, each with ``factor`` times ``clamp_n``.

The animal is one rigid body (its standing hull, see ``hulls.standing``) of ``t.mass``.
Factors of 0.5 and 2 leave the simulator a factor of 2 of error either way before a case
fails; the readings show how much of that margin it uses.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np

from animasim import hulls, injury

SPEED = 4.0  # m/s, the drop's impact speed
PRESS_SPEED = 0.02  # m/s, the plates' approach: under injury.Thresholds.closing


class Case(NamedTuple):
    kind: str  # stand, drop, press or pin
    factor: float = 0.0  # of the threshold the case loads

    @property
    def name(self) -> str:
        return f"{self.kind} x{self.factor:g}" if self.factor else self.kind


CASES = (
    Case("stand"),
    Case("drop", 0.5),
    Case("drop", 2.0),
    Case("press", 0.5),
    Case("press", 2.0),
    Case("pin", 0.5),
    Case("pin", 2.0),
)


def body(animal):
    """The animal's collider for the cases: its Idle clip's end hull, standing."""
    return hulls.standing(hulls.load(animal)["clips"]["Idle"]["end"])


def load(case: Case, t: injury.Thresholds) -> float:
    """What the case puts on the animal: the striker's energy (J) or a plate's force (N)."""
    return case.factor * (t.impact_j if case.kind == "drop" else t.clamp_n)


def striker_mass(case: Case, t: injury.Thresholds) -> float:
    """The drop's cube mass (kg): its energy at ``SPEED``."""
    return 2 * load(case, t) / SPEED**2


class Part(NamedTuple):
    """A box in a case's scene: centre and half-sizes (m) and mass (kg). A plate also has the
    direction it pushes, the force it pushes with and the damping that holds its approach to
    ``PRESS_SPEED``, sliding on a joint along that direction with gravity off."""

    name: str
    pos: np.ndarray
    half: np.ndarray
    mass: float
    push: np.ndarray | None = None
    force: float = 0.0
    damping: float = 0.0


def layout(animal, case: Case, t: injury.Thresholds) -> list[Part]:
    """The case's boxes, just clear of the animal (``body``) standing on the ground at z = 0: a
    cube a fall of ``SPEED`` above the highest point of the back beneath it, or plates touching
    its back or sides; for an animal of ``t.mass``."""
    points = body(animal)
    lo, hi = points.min(axis=0), points.max(axis=0)
    size, mid = hi - lo, (lo + hi) / 2
    gap = 0.002 * size.max()
    if case.kind == "drop":
        s = 0.2 * size.min()
        fall = SPEED**2 / (2 * injury.GRAVITY)
        pos = np.array([mid[0], mid[1], _top(points, mid[:2], s) + fall + s])
        return [Part("striker", pos, np.full(3, s), striker_mass(case, t))]
    sides = {"press": [("plate", 2, 1)], "pin": [("left", 0, -1), ("right", 0, 1)]}
    parts = []
    for name, axis, side in sides.get(case.kind, []):
        half = size / 2 + gap
        half[axis] = 0.02 * size.max()
        pos = mid.copy()
        pos[axis] = (hi if side > 0 else lo)[axis] + side * (gap + half[axis])
        if case.kind == "pin":  # clear of the ground
            pos[2], half[2] = mid[2] + gap, size[2] / 2 - gap
        force = load(case, t)
        push = -side * np.eye(3)[axis]
        parts.append(Part(name, pos, half, t.mass, push, force, force / PRESS_SPEED))
    return parts


def _top(points, xy, half) -> float:
    """The highest point of the points' hull under a square of half-side ``half`` at ``xy``."""
    from scipy.spatial import ConvexHull

    up = ConvexHull(points).equations
    up = up[up[:, 2] > 1e-9]
    grid = np.linspace(-half, half, 9)
    at = np.array([(xy[0] + x, xy[1] + y) for x in grid for y in grid])
    z = np.min(-(at @ up[:, :2].T + up[:, 3]) / up[:, 2], axis=1)
    return float(min(z.max(), points[:, 2].max()))


def timestep(mass: float) -> float:
    """The physics step (s) for an animal of ``mass`` kg: 1 ms for the rat, scaled with size
    (M^(1/3)), within 0.1 to 2 ms."""
    return float(np.clip(1e-3 * (mass / injury.RAT.mass) ** (1 / 3), 1e-4, 2e-3))


def seconds(case: Case, t: injury.Thresholds) -> float:
    """How long to simulate the case: the drop's fall, then ``duration``; a stand settles."""
    fall = SPEED / injury.GRAVITY if case.kind == "drop" else 0.0
    return fall + duration(case, t) + (0.5 if case.kind == "stand" else 0.0)


def duration(case: Case, t: injury.Thresholds) -> float:
    """Seconds to simulate after the load first lands: long enough to settle a press."""
    return 0.3 if case.kind == "drop" else 0.3 + 4 * t.clamp_s


def check(case: Case, t: injury.Thresholds, records: list[dict]) -> dict:
    """The case's result from the scorer's records: what it read against what it loaded, and
    whether it injured as it should (at a factor of at least 1)."""
    contacts = [r for r in records if r["kind"] == "contact"]
    injured = [r for r in records if r["kind"] == "injury"]
    if case.kind == "drop":
        reading = sum(r["energy_j"] for r in contacts)  # the striker's and the ground's
    else:  # the steady crush, which the window's mean reaches when it holds
        reading = max((r["clamp_n"] for r in contacts), default=0.0)
    expected = load(case, t)
    should = case.factor >= 1
    return {
        "case": case.name,
        "load": expected,
        "reading": reading,
        "ratio": reading / expected if expected else None,
        "injured": bool(injured),
        "cause": injured[0]["cause"] if injured else None,
        "ok": bool(injured) == should
        and (not injured or injured[0]["cause"] == ("impact" if case.kind == "drop" else "clamp")),
    }
