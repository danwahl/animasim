"""Spawn all 14 AnimaSim animals in a grid in CARLA.

Client script — same shape as spawn_deer.py, but composes the static.prop.<animal>
blueprints into the menagerie layout that platforms/mujoco/menagerie.py renders.
Anchor with --x/--y/--z (grid centre, in CARLA's world frame, metres) and rotate the
whole grid with --yaw; each animal inherits the grid yaw so they face the same way.

    python spawn_menagerie.py --host 127.0.0.1 --port 2000 \
        --x 0 --y 0 --z 0 --yaw 0

Requires a running CARLA server with the AnimaSim package imported (README.md).
"""

from __future__ import annotations

import argparse
import math

import carla  # provided by the CARLA PythonAPI (not an AnimaSim dependency)

# Same layout MuJoCo's menagerie renders: rows back-to-front, columns left-to-right;
# None marks a gap.
# Coordinates are MuJoCo's world XY (metres); the grid is centred on (0, 0).
COLUMNS_X = (-1.5, -0.5, +0.5, +1.5)
ROWS = (
    {"y": +2.0, "animals": ("horse", "horse_white", "bull", "cow")},
    {"y": -0.5, "animals": ("stag", "deer", "alpaca", "donkey")},
    {"y": -2.0, "animals": ("wolf", "husky", "shibainu", "fox")},
    {"y": -3.0, "animals": (None, "rat", "spider", None)},  # small animals, nearest the camera
)


def _placements():
    for row in ROWS:
        for x, animal in zip(COLUMNS_X, row["animals"], strict=True):
            if animal:
                yield animal, x, row["y"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Spawn the AnimaSim animals in CARLA.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=2000)
    parser.add_argument("--x", type=float, default=0.0, help="grid centre X (m)")
    parser.add_argument("--y", type=float, default=0.0, help="grid centre Y (m)")
    parser.add_argument("--z", type=float, default=0.0, help="ground height (m)")
    parser.add_argument("--yaw", type=float, default=0.0,
                        help="grid yaw in degrees; rotates positions and each animal")
    args = parser.parse_args()

    client = carla.Client(args.host, args.port)
    client.set_timeout(10.0)
    world = client.get_world()
    library = world.get_blueprint_library()

    cos_y = math.cos(math.radians(args.yaw))
    sin_y = math.sin(math.radians(args.yaw))

    placements = list(_placements())
    spawned = 0
    for animal, dx, dy in placements:
        bp_id = f"static.prop.{animal}"
        blueprint = library.find(bp_id)
        if blueprint is None:
            print(f"[animasim] missing blueprint {bp_id!r}; skipping")
            continue
        rx = cos_y * dx - sin_y * dy
        ry = sin_y * dx + cos_y * dy
        transform = carla.Transform(
            carla.Location(x=args.x + rx, y=args.y + ry, z=args.z),
            carla.Rotation(yaw=args.yaw),
        )
        actor = world.spawn_actor(blueprint, transform)
        print(f"Spawned {bp_id} (id={actor.id}) at {transform.location}")
        spawned += 1
    print(f"[animasim] spawned {spawned}/{len(placements)} animals")


if __name__ == "__main__":
    main()
