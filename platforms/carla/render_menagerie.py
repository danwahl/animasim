"""Render the README's CARLA still: the menagerie at a Town10HD junction.

Client script for a running CARLA server with the AnimaSim pack installed (README.md):

    python render_menagerie.py --out carla_menagerie.png

Spawns the grid from spawn_menagerie.py on the road surface, sets ClearNoon and shoots
one 1280x720 frame after 200 ticks. On CARLA 1.0 the camera uses the Cinematic
post-process profile; the default AutomotiveHDR profile imitates a car camera and washes
the scene out.
"""

from __future__ import annotations

import argparse
import math
import queue

import carla  # provided by the CARLA PythonAPI (not an AnimaSim dependency)
from spawn_menagerie import _placements, ground_z

# Grid centre and yaw at a Town10HD junction; the animals face the camera at yaw + 180.
CX, CY, YAW = -47.8, 20.4, 90.0
EYE, TARGET, FOV = (5.0, -3.5, 1.4), (0.0, 0.0, 0.0), 70


def _world(dx, dy):
    c, s = math.cos(math.radians(YAW)), math.sin(math.radians(YAW))
    return CX + c * dx - s * dy, CY + s * dx + c * dy


def main() -> None:
    parser = argparse.ArgumentParser(description="Render the AnimaSim menagerie in CARLA.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=2000)
    parser.add_argument("--out", default="carla_menagerie.png")
    args = parser.parse_args()

    client = carla.Client(args.host, args.port)
    client.set_timeout(30.0)
    world = client.get_world()
    if not world.get_map().name.endswith(("Town10HD", "Town10HD_Opt")):
        world = client.load_world("Town10HD_Opt")
    lib = world.get_blueprint_library()
    original, settings = world.get_settings(), world.get_settings()
    settings.synchronous_mode, settings.fixed_delta_seconds = True, 0.05
    world.apply_settings(settings)
    world.set_weather(carla.WeatherParameters.ClearNoon)

    actors = []
    try:
        for animal, dx, dy in _placements():
            x, y = _world(dx, dy)
            loc = carla.Location(x=x, y=y, z=ground_z(world, x, y))  # z=0 would bury the spider
            actors.append(
                world.spawn_actor(
                    lib.find(f"static.prop.{animal}"),
                    carla.Transform(loc, carla.Rotation(yaw=YAW + 180)),
                )
            )
        bp = lib.find("sensor.camera.rgb")
        for k, v in dict(
            image_size_x=1280, image_size_y=720, fov=FOV, post_process_profile="Cinematic"
        ).items():
            if bp.has_attribute(k):
                bp.set_attribute(k, str(v))
        (ex, ey), (tx, ty) = _world(*EYE[:2]), _world(*TARGET[:2])
        yaw = math.degrees(math.atan2(ty - ey, tx - ex))
        pitch = math.degrees(math.atan2(TARGET[2] - EYE[2], math.hypot(tx - ex, ty - ey)))
        cam = world.spawn_actor(
            bp,
            carla.Transform(
                carla.Location(x=ex, y=ey, z=EYE[2]), carla.Rotation(yaw=yaw, pitch=pitch)
            ),
        )
        actors.append(cam)
        frames = queue.Queue()
        cam.listen(frames.put)
        for _ in range(200):  # lighting, exposure and texture streaming settle
            world.tick()
            image = frames.get(timeout=30)
        cam.stop()
        image.save_to_disk(args.out)
        print(f"[animasim] {len(actors) - 1} animals, wrote {args.out}")
    finally:
        for a in actors:
            a.destroy()
        world.apply_settings(original)


if __name__ == "__main__":
    main()
