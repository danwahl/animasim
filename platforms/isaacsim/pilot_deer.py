"""Pilot the deer in Isaac Sim: play an animation clip (UsdSkel) and drive the deer along
a path. This is the "actor" demo for a quadruped — using UsdSkel + the timeline directly,
NOT omni.anim.people (which is biped-only/deprecated).

    ./run.sh pilot                       # headless, walks the deer forward, saves a screenshot
    ./run.sh pilot --clip Gallop --windowed

The deer USD (one SkelAnimation prim per clip) comes from `./run.sh convert`.
"""

import argparse
from pathlib import Path

from isaaclab.app import AppLauncher

REPO = Path(__file__).resolve().parents[2]
DEFAULT_USD = REPO / "assets/generated/usd/animals/deer/deer.usd"

parser = argparse.ArgumentParser(description="Pilot the deer (animation + motion) in Isaac Sim.")
parser.add_argument("--usd", default=str(DEFAULT_USD))
parser.add_argument("--clip", default="Walk", help="Animation clip name to play.")
parser.add_argument("--speed", type=float, default=1.0, help="Forward speed (m/s).")
parser.add_argument("--steps", type=int, default=400)
parser.add_argument("--windowed", action="store_true")
parser.add_argument("--screenshot", default=str(REPO / "platforms/isaacsim/out/deer_pilot.png"))
AppLauncher.add_app_launcher_args(parser)
args_cli = parser.parse_args()
if not args_cli.windowed:
    args_cli.headless = True

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import isaaclab.sim as sim_utils  # noqa: E402
import omni.timeline  # noqa: E402
import omni.usd  # noqa: E402
from pxr import Gf, UsdGeom, UsdSkel  # noqa: E402


def _design(usd_path: str) -> None:
    sim_utils.GroundPlaneCfg().func("/World/defaultGroundPlane", sim_utils.GroundPlaneCfg())
    light = sim_utils.DistantLightCfg(intensity=3000.0, color=(0.9, 0.9, 0.9))
    light.func("/World/Light", light, translation=(1.0, 0.0, 10.0))
    deer = sim_utils.UsdFileCfg(usd_path=usd_path)
    deer.func("/World/Deer", deer, translation=(0.0, 0.0, 0.0))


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
    prim = stage.GetPrimAtPath("/World/Deer")
    xform = UsdGeom.Xformable(prim)
    for op in xform.GetOrderedXformOps():
        if op.GetOpType() == UsdGeom.XformOp.TypeTranslate:
            op.Set(Gf.Vec3d(x, 0.0, 0.0))
            return
    xform.AddTranslateOp().Set(Gf.Vec3d(x, 0.0, 0.0))


def main() -> None:
    sim_cfg = sim_utils.SimulationCfg(dt=1.0 / 60.0, device=args_cli.device)
    sim = sim_utils.SimulationContext(sim_cfg)
    sim.set_camera_view([5.0, 5.0, 2.5], [2.0, 0.0, 0.6])
    _design(args_cli.usd)
    sim.reset()

    stage = omni.usd.get_context().get_stage()
    bound = _bind_clip(stage, args_cli.clip)
    print(f"[animasim] bound animation: {bound}")

    timeline = omni.timeline.get_timeline_interface()
    timeline.set_looping(True)
    timeline.play()

    dt = 1.0 / 60.0
    steps = args_cli.steps if not args_cli.windowed else 10**9
    for i in range(steps):
        if not simulation_app.is_running():
            break
        _set_x(stage, args_cli.speed * i * dt)
        sim.step()

    if not args_cli.windowed:
        try:
            import omni.kit.viewport.utility as vp

            Path(args_cli.screenshot).parent.mkdir(parents=True, exist_ok=True)
            vp.capture_viewport_to_file(vp.get_active_viewport(), args_cli.screenshot)
            for _ in range(60):
                simulation_app.update()
            print(f"[animasim] screenshot -> {args_cli.screenshot}")
        except Exception as exc:  # noqa: BLE001
            print(f"[animasim] screenshot skipped: {exc!r}")


if __name__ == "__main__":
    main()
    simulation_app.close()
