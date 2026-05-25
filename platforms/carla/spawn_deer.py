"""Spawn the deer prop in CARLA via the Python API.

This is a CLIENT script: it assumes a CARLA server is already running and that the deer
prop has been imported into that build (see README.md — importing new props requires an
Unreal Engine source build). It will not work against a stock CARLA release that lacks the
deer asset.

    python spawn_deer.py --host 127.0.0.1 --port 2000
"""

from __future__ import annotations

import argparse

import carla  # provided by the CARLA PythonAPI (not an AnimaSim dependency)

DEER_BLUEPRINT = "static.prop.deer"


def main() -> None:
    parser = argparse.ArgumentParser(description="Spawn the deer prop in CARLA.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=2000)
    parser.add_argument("--x", type=float, default=0.0)
    parser.add_argument("--y", type=float, default=0.0)
    parser.add_argument("--z", type=float, default=0.5)
    parser.add_argument("--yaw", type=float, default=0.0)
    args = parser.parse_args()

    client = carla.Client(args.host, args.port)
    client.set_timeout(10.0)
    world = client.get_world()

    blueprint = world.get_blueprint_library().find(DEER_BLUEPRINT)
    if blueprint is None:
        raise SystemExit(
            f"Blueprint {DEER_BLUEPRINT!r} not found. Import the deer prop into your CARLA "
            "build first (see platforms/carla/README.md)."
        )

    transform = carla.Transform(
        carla.Location(x=args.x, y=args.y, z=args.z),
        carla.Rotation(yaw=args.yaw),
    )
    actor = world.spawn_actor(blueprint, transform)
    print(f"Spawned {DEER_BLUEPRINT} (id={actor.id}) at {transform.location}")


if __name__ == "__main__":
    main()
