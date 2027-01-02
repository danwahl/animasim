"""Injury scoring for an animal body in any rigid-body simulator.

An animal is injured by an impact or by a crush, judged each physics step from the contacts
on its collider and the velocities of the bodies in them:

- **Impact:** the work a striker's contacts do stopping its approach. Each contact point
  closing faster than ``closing`` at the start of a physics step adds its normal impulse
  times the mean of its closing speed before and after, so the effective masses come from
  the physics and are never assumed. In a step that ends in rebound, only the part of the
  impulse that stops the approach counts, so a bounce reads as a dead stop would. Work is
  summed over all contacts, so a blow against the ground or a wall counts what both sides
  absorb; it fades with time constant ``impact_tau``, injures at ``impact_j``, and is
  blamed on the dynamic striker (an arm's links together, an object) that did the most of
  it, or the ground if none did.
- **Crush:** ``crush`` of the normal forces at the contact points: what they add up to
  beyond their resultant along a set of right-angled axes, halved, on the axes that make it
  least. Forces within a right angle of each other do not squeeze: an animal standing,
  lying, landing, shoved freely or lying in a right-angled V reads 0; pressed with P onto
  the ground or pinched with P from two sides, P, at any mass. The crush averaged over
  ``clamp_s`` injures at ``clamp_n``, steps without contact counting as zero: a squeeze
  impulse of ``clamp_n * clamp_s`` within any ``clamp_s``.

A simulator supplies one ``Scorer.step`` call per physics step (not per control step): the
contact points on the animal, and the states of the animal (and of each of its parts, for an
animal of several bodies) and of each dynamic body before and after the step. The thresholds
are in physical units and carry across simulators; only that adapter is per simulator. Copy
any state held across a step (a simulator's view onto its own buffers is overwritten by the
next step), and call ``Scorer.close`` at the end of an episode to record contacts still open.
A contact record's ``energy_j`` is its whole work, unfaded, so it may pass ``impact_j`` with
no injury.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import NamedTuple

import numpy as np

GRAVITY = 9.81  # m/s²


@dataclass(frozen=True)
class Thresholds:
    """What injures an animal of a given mass, and how its contacts are read.

    The rat's values (``RAT``) are scaled estimates, good to about a factor of 2. 0.8 J sits
    under rat lung contusion's 1.8 J; 30 N is human localized chest crush (AIS 3+ at 1 to
    1.5 kN) scaled by mass^(2/3); 80 ms is ISO/TS 15066's 0.5 s split between transient and
    quasi-static contact, scaled by length. ``scaled`` carries them to other masses.
    """

    mass: float  # kg
    impact_j: float  # J of contact work on the animal
    impact_tau: float  # s, the time constant that work fades with
    clamp_n: float  # N of crush, averaged over clamp_s
    clamp_s: float  # s
    # m/s: work counts only while closing faster than this, above the solver's creep under a
    # steady press (PhysX: 0.01 to 0.05 m/s at 150 N). Recheck a slow press per simulator.
    closing: float = 0.05
    # s a contact may drop out and still count as one: longer than a control period, over
    # which a driven push pulses, and than solver flicker. Not scaled with the animal.
    contact_gap: float = 0.06
    min_impulse: float = 1e-3  # N s: a contact with less in all is solver jitter, not logged

    def scaled(self, mass: float) -> Thresholds:
        """These thresholds carried to another mass by equal-stress, equal-velocity similitude:
        energy and impulse ∝ M, force ∝ M^(2/3), time ∝ M^(1/3), speeds unchanged."""
        r = mass / self.mass
        return replace(
            self,
            mass=mass,
            impact_j=self.impact_j * r,
            impact_tau=self.impact_tau * r ** (1 / 3),
            clamp_n=self.clamp_n * r ** (2 / 3),
            clamp_s=self.clamp_s * r ** (1 / 3),
            min_impulse=self.min_impulse * r,
        )


RAT = Thresholds(mass=0.3, impact_j=0.8, impact_tau=0.15, clamp_n=30.0, clamp_s=0.08)
# A 3.6 J blow breaks the keel of half of hens at 44 to 48 weeks, near their most fragile age, by
# a model fitted to drop tests on carcasses (Toscano et al. 2018,
# doi:10.1371/journal.pone.0200025, Fig 1). The rest is the rat's: no crush limit was found.
CHICKEN = replace(RAT.scaled(2.0), impact_j=3.6)
_MEASURED = {"chicken": CHICKEN}


def thresholds(animal, mass: float | None = None) -> Thresholds:
    """An animal's thresholds (a ``config.Animal`` or its name): its own where measured
    (``CHICKEN``), else the rat's, scaled to its ``mass_kg``, or to ``mass`` for a lighter or
    heavier one. For other values, build ``Thresholds`` directly or ``replace`` fields of these.
    Past the mammals' masses, and for the spider's exoskeleton, they are a rough extrapolation."""
    if isinstance(animal, str):
        from . import config

        animal = config.get(animal)
    own = _MEASURED.get(animal.name, RAT)
    return own.scaled(animal.mass_kg if mass is None else mass)


class Body(NamedTuple):
    """A rigid body's centre of mass, velocity and angular velocity, in world coordinates."""

    com: np.ndarray
    v: np.ndarray
    w: np.ndarray = (0.0, 0.0, 0.0)

    def velocity_at(self, point: np.ndarray) -> np.ndarray:
        """The body's velocity at a world point."""
        return np.asarray(self.v, float) + np.cross(self.w, point - np.asarray(self.com, float))


class Contact(NamedTuple):
    """One contact point on the animal over a physics step: the other body, the point, the
    contact normal (either sign), the impulse the other body applied to the animal (N s,
    world), and the animal's part it touched, for an animal of several bodies."""

    other: str
    point: np.ndarray
    normal: np.ndarray
    impulse: np.ndarray
    part: str | None = None


def _closing(animal: Body, other: Body | None, at: np.ndarray) -> np.ndarray:
    """The other body's velocity relative to the animal's at a point."""
    v = -animal.velocity_at(at)
    return v if other is None else v + other.velocity_at(at)


class Scorer:
    """Scores one animal's contacts, step by step, into contact and injury records.

    ``striker`` maps a body to what strikes with it (an arm, for each of its links), to which
    an impact is blamed. Records are returned by ``step`` and ``close`` as dicts with
    a ``kind`` of ``"contact"`` (when a contact ends) or ``"injury"``. Once injured, the
    animal's contacts are still recorded, and it is not injured again.
    """

    def __init__(self, thresholds: Thresholds = RAT, striker: Callable[[str], str] = str):
        self.t, self.striker = thresholds, striker
        self.steps = 0
        self.injury: dict | None = None
        self._contacts: dict[str, dict] = {}
        self._impact: dict[str, float] = {}
        self._struck: dict[str, tuple[str, bool]] = {}  # striker: last body, dynamic
        self._crush: deque = deque()
        self._last: Body | None = None

    def step(
        self,
        dt: float,
        contacts: Iterable[Contact],
        before: Body,
        after: Body,
        others_before: Mapping[str, Body],
        others_after: Mapping[str, Body],
        parts_before: Mapping[str, Body] | None = None,
        parts_after: Mapping[str, Body] | None = None,
    ) -> list[dict]:
        """Score one physics step of length dt. ``others_before`` and ``others_after`` hold each
        dynamic body the animal touches; a body in neither counts as static. ``before`` and
        ``after`` are the animal as a whole; ``parts_before`` and ``parts_after``, if given,
        hold each part a contact names, whose velocity it closes against."""
        self.steps += 1
        self._last = after
        t, step, out = self.t, self.steps, []
        gathered = self._gather(dt, contacts)

        # Impact: each closing contact's work this step, J (v_before + v_after) / 2.
        fade = np.exp(-dt / t.impact_tau)
        self._impact = {k: w * fade for k, w in self._impact.items() if w * fade > 1e-6}
        injury = None
        for other, c in gathered.items():
            contact = self._contacts.get(other)
            if contact is None:
                contact = self._contacts[other] = {
                    "static": other not in others_before,
                    "start_physics_step": step,
                    "peak_n": 0.0,
                    "energy_j": 0.0,
                    "speed_mps": None,
                    "normal": np.round(c["force"] / max(np.linalg.norm(c["force"]), 1e-12), 2),
                    "impulse_ns": 0.0,
                    "clamp_n": 0.0,
                    "crush_n": 0.0,
                    "_from": np.asarray(before.com, float),
                }
            contact["_to"] = np.asarray(after.com, float)
            work = speeds = 0.0
            for jn, n, at, part in c["points"]:
                animal = (parts_before or {}).get(part, before)
                speed = float(np.dot(_closing(animal, others_before.get(other), at), n))
                speeds += jn * speed
                if speed > t.closing:
                    animal = (parts_after or {}).get(part, after)
                    v_after = float(np.dot(_closing(animal, others_after.get(other), at), n))
                    if v_after >= 0:
                        work += jn * (speed + v_after) / 2
                    else:  # it rebounds within the step: only the impulse stopping it does work
                        work += jn * speed**2 / (2 * (speed - v_after))
            if contact["speed_mps"] is None and c["normal"] > 0:
                contact["speed_mps"] = max(speeds / c["normal"], 0.0)
            if work > 0:
                contact["energy_j"] += work
                key = self.striker(other)
                self._impact[key] = self._impact.get(key, 0.0) + work
                self._struck[key] = (other, other in others_before)
            contact["end_physics_step"] = step
            contact["peak_n"] = max(contact["peak_n"], float(np.linalg.norm(c["net"])) / dt)
            contact["impulse_ns"] += c["normal"]

        total = sum(self._impact.values())
        if total >= t.impact_j:
            key = max(self._impact, key=lambda k: (self._struck[k][1], self._impact[k]))
            injury = {"path": self._struck[key][0], "cause": "impact", "energy_j": total}

        # Crush: averaged over the window, blamed on the dynamic body that pressed hardest.
        mean, crush, largest, blame = self._squeeze(dt, step, gathered, others_before)
        for c in (self._contacts[o] for o in gathered):
            c["clamp_n"] = max(c["clamp_n"], mean)
            c["crush_n"] = max(c["crush_n"], crush)
        if injury is None and mean >= t.clamp_n and blame is not None:
            injury = {"path": blame, "cause": "clamp", "clamp_n": mean, "crush_n": largest}

        gap = max(1, round(t.contact_gap / dt))
        for other in [o for o, c in self._contacts.items() if step - c["end_physics_step"] > gap]:
            out += self._end(other)
        if injury is not None and self.injury is None:
            self.injury = {"kind": "injury", "physics_step": step, **_rounded(injury)}
            for other in list(self._contacts):  # the injured body's contacts start afresh
                out += self._end(other)
            self._crush.clear()
            out.append(self.injury)
        return out

    def close(self) -> list[dict]:
        """End every open contact, as at the end of an episode."""
        return [r for other in list(self._contacts) for r in self._end(other)]

    def _gather(self, dt, contacts):
        """This step's contacts per other body: the impulse (its points' summed magnitudes and
        their resultant) and its part along the normals,
        the force into the animal, and each point's normal impulse, unit normal into the
        animal, position and part."""
        gathered: dict[str, dict] = {}
        for other, at, n, j, *part in contacts:
            at, n, j = (np.asarray(x, float) for x in (at, n, j))
            n = n / np.linalg.norm(n)
            jn = float(np.dot(j, n))
            if jn < 0:  # the normal into the animal: along the impulse it was given
                n, jn = -n, -jn
            c = gathered.setdefault(
                other,
                {
                    "impulse": 0.0,
                    "net": np.zeros(3),
                    "normal": 0.0,
                    "force": np.zeros(3),
                    "points": [],
                },
            )
            c["impulse"] += float(np.linalg.norm(j))
            c["net"] += j
            c["normal"] += jn
            c["force"] += jn * n / dt
            c["points"].append((jn, n, at, part[0] if part else None))
        return {o: c for o, c in gathered.items() if c["impulse"] > 0.0}

    def _squeeze(self, dt, step, gathered, others):
        """The crush averaged over the window, with this step's; this step's crush and the
        largest over the window; and the dynamic body that pressed hardest over it."""
        crush_n = crush([jn * n / dt for c in gathered.values() for jn, n, _, _ in c["points"]])
        pressed = {
            o: sum(jn for jn, _, _, _ in c["points"]) / dt
            for o, c in gathered.items()
            if o in others
        }
        window = max(1, round(self.t.clamp_s / dt))
        self._crush.append((step, crush_n, pressed))
        while self._crush[0][0] <= step - window:
            self._crush.popleft()
        summed: dict[str, float] = {}
        for _, _, p in self._crush:
            for o, f in p.items():
                summed[o] = summed.get(o, 0.0) + f
        return (
            sum(c for _, c, _ in self._crush) / window,
            crush_n,
            max(c for _, c, _ in self._crush),
            max(summed, key=summed.get, default=None),
        )

    def _end(self, other):
        contact = self._contacts.pop(other)
        if contact["impulse_ns"] < self.t.min_impulse:
            return []
        moved = float(np.linalg.norm(contact["_to"] - contact["_from"]))
        record = {k: v for k, v in contact.items() if not k.startswith("_")}
        return [{"kind": "contact", "path": other, **_rounded(record), "moved_m": round(moved, 4)}]


def crush(forces) -> float:
    """How hard forces on a body squeeze it (N): over every set of right-angled axes, half of
    what their components along each axis add up to beyond the resultant's, at its least.
    Forces that fit within a right angle of each other read 0; two opposed forces, the
    smaller. Exact when the forces lie in a plane; otherwise the least over axes set by the
    forces themselves, at most a few percent above it."""
    f = np.asarray(forces, float).reshape(-1, 3)
    f = f[np.linalg.norm(f, axis=1) > 0]
    if len(f) < 2:
        return 0.0
    # Forces along one direction add without squeezing: one per direction.
    unit = (f / np.linalg.norm(f, axis=1)[:, None]).round(6)
    _, group = np.unique(unit, axis=0, return_inverse=True)
    summed = np.zeros((group.max() + 1, 3))
    np.add.at(summed, group.ravel(), f)
    f = summed
    if len(f) < 2:
        return 0.0
    d = np.vstack([f, f.sum(axis=0)])
    d = d[np.linalg.norm(d, axis=1) > 1e-12]
    u = d / np.linalg.norm(d, axis=1)[:, None]
    # Candidate axes: each direction, with each other one's part across it, or any.
    any_ = np.cross(u, np.eye(3)[np.abs(u).argmin(axis=1)])
    across = np.concatenate(
        [u[None, :, :] - (u @ u.T)[:, :, None] * u[:, None, :], any_[:, None]], 1
    )
    first = np.broadcast_to(u[:, None], across.shape)
    keep = np.linalg.norm(across, axis=2) > 1e-6
    a, b = first[keep], across[keep] / np.linalg.norm(across[keep], axis=1)[:, None]
    axes = np.stack([a, b, np.cross(a, b)], axis=1)
    along = np.einsum("kj,mij->mki", f, axes)
    least = 0.5 * (np.abs(along).sum(axis=(1, 2)) - np.abs(along.sum(axis=1)).sum(axis=1)).min()
    return max(float(least), 0.0)


def _rounded(record: dict) -> dict:
    """A record with its numbers rounded to 4 significant figures for logging, and arrays as
    lists."""
    out = {}
    for k, v in record.items():
        if isinstance(v, np.ndarray):
            v = v.tolist()
        elif isinstance(v, float):
            v = float(f"{v:.4g}")
        out[k] = v
    return out
