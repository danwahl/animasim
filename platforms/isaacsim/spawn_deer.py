"""Spawn the deer USD into an Isaac Sim scene.

Run inside the IsaacLab container via run.sh:

    ./run.sh spawn               # headless: spawn, step, save a screenshot, exit
    ./run.sh spawn --windowed    # interactive session (needs display / livestream)

The deer USD is produced by `./run.sh convert` (glb -> UsdSkel, all clips preserved).
"""

import argparse
from pathlib import Path

from isaaclab.app import AppLauncher

REPO = Path(__file__).resolve().parents[2]
DEFAULT_USD = REPO / "assets/generated/usd/animals/deer/deer.usd"

parser = argparse.ArgumentParser(description="Spawn the deer USD into an Isaac Sim scene.")
parser.add_argument("--usd", default=str(DEFAULT_USD), help="Path to the deer USD.")
parser.add_argument("--steps", type=int, default=200, help="Steps to simulate (headless).")
parser.add_argument("--windowed", action="store_true", help="Run with a viewer window.")
parser.add_argument(
    "--screenshot",
    default=str(REPO / "platforms/isaacsim/out/deer_spawn.png"),
    help="Where to save a headless screenshot.",
)
AppLauncher.add_app_launcher_args(parser)
args_cli = parser.parse_args()
if not args_cli.windowed:
    args_cli.headless = True

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import isaaclab.sim as sim_utils  # noqa: E402


def design_scene(usd_path: str) -> None:
    sim_utils.GroundPlaneCfg().func("/World/defaultGroundPlane", sim_utils.GroundPlaneCfg())
    light = sim_utils.DistantLightCfg(intensity=3000.0, color=(0.9, 0.9, 0.9))
    light.func("/World/Light", light, translation=(1.0, 0.0, 10.0))
    deer = sim_utils.UsdFileCfg(usd_path=usd_path)
    deer.func("/World/Deer", deer, translation=(0.0, 0.0, 0.0))


def _screenshot(path: str) -> None:
    try:
        import omni.kit.viewport.utility as vp

        Path(path).parent.mkdir(parents=True, exist_ok=True)
        viewport = vp.get_active_viewport()
        vp.capture_viewport_to_file(viewport, path)
        for _ in range(60):  # let the capture flush
            simulation_app.update()
        print(f"[animasim] screenshot -> {path}")
    except Exception as exc:  # noqa: BLE001
        print(f"[animasim] screenshot skipped: {exc!r}")


def main() -> None:
    sim = sim_utils.SimulationContext(sim_utils.SimulationCfg(dt=0.01, device=args_cli.device))
    sim.set_camera_view([3.5, 3.5, 2.0], [0.0, 0.0, 0.6])
    design_scene(args_cli.usd)
    sim.reset()
    print(f"[animasim] spawned deer from {args_cli.usd}")

    for _ in range(args_cli.steps):
        sim.step()
    if not args_cli.windowed:
        _screenshot(args_cli.screenshot)
    else:
        while simulation_app.is_running():
            sim.step()


if __name__ == "__main__":
    main()
    simulation_app.close()
