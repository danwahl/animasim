"""An animal crosses the road: spawn walker.pedestrian.<animal> beside the road nearest
--x/--y and walk (or run) it straight across to the far side.

Client script. Requires a running CARLA 1.0 server with the AnimaSim pack installed
(README.md). The crossing starts after --delay seconds, or with --trigger, once a
vehicle comes within that many metres, which makes it a test of a driving stack:

    python cross_road.py --animal deer --x -47.8 --y 20.4 --gait run --trigger 30

Speeds are the blueprint's recommended walk and run, the gait speeds its animation was
made for. It follows the server's ticks: in synchronous mode another client (the driving
stack) ticks the world.
"""

from __future__ import annotations

import argparse
import math

import carla  # provided by the CARLA PythonAPI (not an AnimaSim dependency)
from spawn_menagerie import ground_z

STEP = 0.25  # m, when measuring the road
MARGIN = 1.5  # m beyond the outer driving lanes, where the crossing starts and ends


def along(p: carla.Location, v: carla.Vector3D, k: float) -> carla.Location:
    return carla.Location(x=p.x + k * v.x, y=p.y + k * v.y, z=p.z + k * v.z)


def road_edge(cmap, start: carla.Location, v: carla.Vector3D) -> carla.Location:
    """The last point from start along v that still lies on a driving lane, then MARGIN on."""
    p = start
    while cmap.get_waypoint(
        along(p, v, STEP), project_to_road=False, lane_type=carla.LaneType.Driving
    ):
        p = along(p, v, STEP)
    return along(p, v, MARGIN)


def main() -> None:
    parser = argparse.ArgumentParser(description="An animal crosses the road.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=2000)
    parser.add_argument("--animal", default="deer")
    parser.add_argument("--x", type=float, default=0.0, help="a point near the road (m)")
    parser.add_argument("--y", type=float, default=0.0)
    parser.add_argument("--gait", choices=("walk", "run"), default="walk")
    parser.add_argument(
        "--from-right", action="store_true", help="cross from the lane's right side"
    )
    parser.add_argument("--delay", type=float, default=2.0, help="seconds standing before crossing")
    parser.add_argument(
        "--trigger",
        type=float,
        default=0.0,
        help="start once a vehicle is this close (m); 0 waits --delay only",
    )
    args = parser.parse_args()

    client = carla.Client(args.host, args.port)
    client.set_timeout(10.0)
    world = client.get_world()
    cmap = world.get_map()
    blueprint = world.get_blueprint_library().find(f"walker.pedestrian.{args.animal}")
    speed = float(
        blueprint.get_attribute("speed").recommended_values[1 if args.gait == "walk" else 2]
    )

    wp = cmap.get_waypoint(carla.Location(x=args.x, y=args.y), lane_type=carla.LaneType.Driving)
    right = wp.transform.get_right_vector()
    k = (-1 if args.from_right else 1) / math.hypot(right.x, right.y)
    right = carla.Vector3D(x=k * right.x, y=k * right.y, z=0)
    left = carla.Vector3D(x=-right.x, y=-right.y, z=0)
    near = road_edge(cmap, wp.transform.location, left)
    far = road_edge(cmap, wp.transform.location, right)
    width = math.hypot(far.x - near.x, far.y - near.y)
    near.z = ground_z(world, near.x, near.y) + 1.0  # the capsule settles onto the ground
    yaw = math.degrees(math.atan2(right.y, right.x))
    walker = world.spawn_actor(blueprint, carla.Transform(near, carla.Rotation(yaw=yaw)))
    print(f"{blueprint.id} (id={walker.id}) crosses {width:.1f} m at {speed} m/s")

    now = lambda: world.get_snapshot().timestamp.elapsed_seconds  # noqa: E731
    try:
        start = now()
        while True:
            world.wait_for_tick()
            if args.trigger:
                here = walker.get_location()
                cars = world.get_actors().filter("vehicle.*")
                if any(c.get_location().distance(here) < args.trigger for c in cars):
                    break
            elif now() - start >= args.delay:
                break
        # Give up at three times the expected crossing time: a car may have knocked it down.
        start, limit = now(), 3 * width / speed
        while now() - start < limit:
            p = walker.get_location()
            if (far.x - p.x) * right.x + (far.y - p.y) * right.y <= 0:
                print("crossed")
                break
            walker.apply_control(carla.WalkerControl(direction=right, speed=speed))
            world.wait_for_tick()
        else:
            print("did not cross")
        walker.apply_control(carla.WalkerControl(speed=0.0))
    except KeyboardInterrupt:
        walker.destroy()


if __name__ == "__main__":
    main()
