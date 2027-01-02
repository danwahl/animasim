"""Which gait an animal moves in at a given speed, and how fast to play it.

``hulls.load(animal)["gaits"]`` gives each gait clip the body speed that keeps its planted feet
still at its own rate. At any other speed the clip plays at speed / that speed, so its legs
turn over faster or slower than its author drew them. Each gait then covers the speeds where
its strides per second (a gait clip's loop is one stride) come nearer than the next gait's, in
ratio, to those of a real quadruped of the animal's mass (or a hen's, for the chicken), starting
at least 10% below its own speed.

    clip, rate = gaits.at("deer", 2.0)  # ("Walk", 2.3)
    t += dt * rate                      # the clip's time, which loops every loops[clip]

The assets have no trot, which real animals use between the two: a fast walk stands in for it.
"""

from __future__ import annotations

import math
from functools import cache

from . import config, hulls

# Strides per second of a hen at 1.04 m/s, by its stride frequency 2.01 U^0.53 Hz (Rose et al.
# 2016, doi:10.1038/srep24292). That is a Froude number U²/(g·hip height) of 0.5 for the chicken;
# a tinamou changes from walk to run between 0.4 and 0.6 (Hancock et al. 2007,
# doi:10.1111/j.1474-919x.2007.00688.x). The chicken's clips then change at 0.98 m/s.
CHICKEN_RATE = 2.05
MARGIN = 0.9  # a gait starts at this fraction of its clip's own speed at the latest


def stride_rate(mass_kg: float) -> float:
    """Strides per second of a quadruped of this mass where it changes from trot to gallop,
    fitted to 16 species from mouse to horse; galloping faster barely raises it (Heglund &
    Taylor 1988, J. Exp. Biol. 138:301-318, eq. 4)."""
    return 4.19 * mass_kg**-0.150


def natural_rate(animal: config.Animal) -> float:
    """Strides per second at which the animal changes gait: the chicken's own, or a quadruped's
    of its mass."""
    return CHICKEN_RATE if animal.name == "chicken" else stride_rate(animal.mass_kg)


def ranges(animal) -> dict[str, tuple[float, float]]:
    """The animal's gaits, slowest first: ``{clip: (from, speed)}``, the body speed from which
    it moves in that gait and the one the clip was drawn for (m/s). Takes a ``config.Animal``
    or its name."""
    return dict(_ranges(animal if isinstance(animal, str) else animal.name))


@cache
def _ranges(name: str) -> dict[str, tuple[float, float]]:
    animal, data = config.get(name), hulls.load(name)
    order = sorted((g["speed"], clip) for clip, g in data["gaits"].items())
    natural = natural_rate(animal)
    out, last = {}, None
    for speed, clip in order:
        stride = speed * data["loops"][clip]  # m
        # The two clips' stride rates, v / stride, straddle the natural one evenly here.
        even = natural * math.sqrt(last * stride) if last else 0.0
        out[clip] = (min(even, MARGIN * speed), speed)
        last = stride
    return out


def at(animal, speed: float) -> tuple[str, float]:
    """The clip to play at this body speed (m/s) and its playback rate; at rest, Idle."""
    if speed <= 0:
        return "Idle", 1.0
    clip, (_, own) = [(c, r) for c, r in ranges(animal).items() if speed >= r[0]][-1]
    return clip, speed / own
