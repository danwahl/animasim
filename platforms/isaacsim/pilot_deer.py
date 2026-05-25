"""Pilot the deer in Isaac Sim: play an animation clip (UsdSkel) and drive the deer along
a path. This is the "actor" demo for a quadruped — using UsdSkel + the timeline directly,
NOT omni.anim.people (which is biped-only/deprecated).

Uses only the base Isaac Sim API (``isaacsim.core``); runs in NVIDIA's stock Isaac Sim
container, no IsaacLab required.

    ./run.sh pilot                       # headless, walks the deer forward, saves a screenshot
    ./run.sh pilot --clip Gallop --windowed

The deer USD (one SkelAnimation prim per clip) comes from `./run.sh convert`.
"""

import argparse
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_USD = REPO / "assets/generated/usd/animals/deer/deer.usd"

parser = argparse.ArgumentParser(description="Pilot the deer (animation + motion) in Isaac Sim.")
parser.add_argument("--usd", default=str(DEFAULT_USD))
parser.add_argument("--clip", default="Walk", help="Animation clip name to play.")
parser.add_argument("--speed", type=float, default=1.0, help="Forward speed (m/s).")
parser.add_argument("--steps", type=int, default=400)
parser.add_argument("--windowed", action="store_true")
parser.add_argument("--screenshot", default=str(REPO / "platforms/isaacsim/out/deer_pilot.png"))
args = parser.parse_args()

from isaacsim import SimulationApp  # noqa: E402

simulation_app = SimulationApp({"headless": not args.windowed})

import omni.timeline  # noqa: E402
import omni.usd  # noqa: E402
from isaacsim.core.api import World  # noqa: E402
from isaacsim.core.utils.stage import add_reference_to_stage  # noqa: E402
from isaacsim.core.utils.viewports import set_camera_view  # noqa: E402
from pxr import Gf, UsdGeom, UsdLux, UsdSkel  # noqa: E402


def _bind_clip(stage, clip: str) -> str | None:
    """Bind the named SkelAnimation as the active animation source. Returns its path."""
    chosen = None
    for prim in stage.Traverse():
        if prim.IsA(UsdSkel.Animation):
            if prim.GetName() == clip:
                chosen = prim
                break
            chosen = chosen or prim  # fall back to the first clip
    if chosen is None:
        return None
    for prim in stage.Traverse():
        if prim.IsA(UsdSkel.Root) or prim.IsA(UsdSkel.Skeleton):
            UsdSkel.BindingAPI.Apply(prim).CreateAnimationSourceRel().SetTargets([chosen.GetPath()])
    return chosen.GetPath().pathString


def _set_x(stage, x: float) -> None:
    xform = UsdGeom.Xformable(stage.GetPrimAtPath("/World/Deer"))
    for op in xform.GetOrderedXformOps():
        if op.GetOpType() == UsdGeom.XformOp.TypeTranslate:
            op.Set(Gf.Vec3d(x, 0.0, 0.0))
            return
    xform.AddTranslateOp().Set(Gf.Vec3d(x, 0.0, 0.0))


def main() -> None:
    world = World(stage_units_in_meters=1.0)
    world.scene.add_default_ground_plane()
    add_reference_to_stage(usd_path=args.usd, prim_path="/World/Deer")

    stage = omni.usd.get_context().get_stage()
    UsdLux.DistantLight.Define(stage, "/World/Light").CreateIntensityAttr(3000.0)
    set_camera_view(eye=[5.0, 5.0, 2.5], target=[2.0, 0.0, 0.6])

    bound = _bind_clip(stage, args.clip)
    print(f"[animasim] bound animation: {bound}")

    world.reset()
    timeline = omni.timeline.get_timeline_interface()
    timeline.set_looping(True)
    timeline.play()

    dt = 1.0 / 60.0
    steps = args.steps if not args.windowed else 10**9
    for i in range(steps):
        if not simulation_app.is_running():
            break
        _set_x(stage, args.speed * i * dt)
        world.step(render=True)

    if not args.windowed:
        try:
            import omni.kit.viewport.utility as vp

            Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
            vp.capture_viewport_to_file(vp.get_active_viewport(), args.screenshot)
            for _ in range(60):
                simulation_app.update()
            print(f"[animasim] screenshot -> {args.screenshot}")
        except Exception as exc:  # noqa: BLE001
            print(f"[animasim] screenshot skipped: {exc!r}")


if __name__ == "__main__":
    main()
    simulation_app.close()
