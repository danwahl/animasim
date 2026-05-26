"""Spawn the deer USD into an Isaac Sim scene.

Uses only the base Isaac Sim API (``isaacsim.core``), so it runs in NVIDIA's stock Isaac
Sim container — no IsaacLab required. Run via run.sh:

    ./run.sh spawn               # headless: spawn, step, save a screenshot, exit
    ./run.sh spawn --windowed    # interactive session (needs display / livestream)

The deer USD is produced by `./run.sh convert` (glb -> UsdSkel, all clips preserved).
"""

import argparse
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_USD = REPO / "assets/generated/usd/animals/deer/deer.usd"


def real_world_scale(usd_path: str, override: float) -> float:
    """Source models are oversized; scale per platform (not by editing the mesh). The factor
    lives in assets/generated/metadata/<animal>.json (scale_to_meters)."""
    if override > 0:
        return override
    meta = REPO / "assets/generated/metadata" / f"{Path(usd_path).stem}.json"
    if meta.exists():
        return float(json.loads(meta.read_text())["scale_to_meters"])
    return 1.0


def apply_scale(stage, prim_path: str, s: float) -> None:
    """Set the prim's scale to real-world size. add_reference_to_stage already authors an
    xformOp:scale, so set that op rather than adding a second one (which errors)."""
    from pxr import Gf, UsdGeom

    xform = UsdGeom.Xformable(stage.GetPrimAtPath(prim_path))
    for op in xform.GetOrderedXformOps():
        if op.GetOpName() == "xformOp:scale":
            op.Set(Gf.Vec3f(s, s, s))
            return
    xform.AddScaleOp().Set(Gf.Vec3f(s, s, s))


parser = argparse.ArgumentParser(description="Spawn the deer USD into an Isaac Sim scene.")
parser.add_argument("--usd", default=str(DEFAULT_USD), help="Path to the deer USD.")
parser.add_argument("--scale", type=float, default=0.0, help="Scale (0 = real-world).")
parser.add_argument("--steps", type=int, default=200, help="Steps to simulate (headless).")
parser.add_argument("--windowed", action="store_true", help="Run with a viewer window.")
parser.add_argument(
    "--screenshot",
    default=str(REPO / "platforms/isaacsim/out/deer_spawn.png"),
    help="Where to save a headless screenshot.",
)
args = parser.parse_args()

from isaacsim import SimulationApp  # noqa: E402

simulation_app = SimulationApp({"headless": not args.windowed})

import omni.usd  # noqa: E402
from isaacsim.core.api import World  # noqa: E402
from isaacsim.core.utils.stage import add_reference_to_stage  # noqa: E402
from isaacsim.core.utils.viewports import set_camera_view  # noqa: E402
from pxr import UsdLux  # noqa: E402


def _screenshot(path: str) -> None:
    try:
        import omni.kit.viewport.utility as vp

        Path(path).parent.mkdir(parents=True, exist_ok=True)
        vp.capture_viewport_to_file(vp.get_active_viewport(), path)
        for _ in range(60):  # let the capture flush
            simulation_app.update()
        print(f"[animasim] screenshot -> {path}")
    except Exception as exc:  # noqa: BLE001
        print(f"[animasim] screenshot skipped: {exc!r}")


def main() -> None:
    world = World(stage_units_in_meters=1.0)
    world.scene.add_default_ground_plane()
    add_reference_to_stage(usd_path=args.usd, prim_path="/World/Deer")

    stage = omni.usd.get_context().get_stage()
    apply_scale(stage, "/World/Deer", real_world_scale(args.usd, args.scale))
    UsdLux.DistantLight.Define(stage, "/World/Light").CreateIntensityAttr(3000.0)
    set_camera_view(eye=[3.5, 3.5, 2.0], target=[0.0, 0.0, 0.6])

    world.reset()
    print(f"[animasim] spawned deer from {args.usd}")

    for _ in range(args.steps):
        world.step(render=True)
    if not args.windowed:
        _screenshot(args.screenshot)
    else:
        while simulation_app.is_running():
            world.step(render=True)


if __name__ == "__main__":
    main()
    simulation_app.close()
