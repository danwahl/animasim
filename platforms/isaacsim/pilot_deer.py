"""Pilot the deer in Isaac Sim: play an animation clip (UsdSkel) and drive the deer along
a path. This is the "actor" demo for a quadruped — using UsdSkel + the timeline directly,
NOT omni.anim.people (which is biped-only/deprecated).

Uses only the base Isaac Sim API (``isaacsim.core``); runs in NVIDIA's stock Isaac Sim
container, no IsaacLab required.

    ./run.sh pilot                       # headless, walks the deer; saves a still
    ./run.sh pilot --record              # also capture a frame sequence (run.sh -> mp4/gif)
    ./run.sh pilot --clip Gallop --windowed

The deer USD (one SkelAnimation prim per clip) comes from `./run.sh convert`. `--record`
writes frames that run.sh encodes into an mp4/gif on the host.
"""

import argparse
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_USD = REPO / "assets/generated/usd/animals/deer/deer.usd"
OUT = REPO / "platforms/isaacsim/out"

# The deer is referenced under a rig Xform we control: the rig carries the world pose
# (heading yaw + translation along the path), the child carries the asset's own scale.
RIG = "/World/DeerRig"
DEER = "/World/DeerRig/Deer"

# The converted deer faces world -Y at rest; a +90 deg yaw turns it to +X, its travel
# direction. The fixed 3/4 camera (45 deg off +X) then shows its side as it walks.
_HEADING_DEG = 90.0
# Key light from the camera's side (front, upper) so the lens sees the lit side, not shadow.
_LIGHT_EMISSION = (-1.0, 1.0, -1.6)
# Fixed 3/4 view; the deer translates across this framing. Kept close for a clear view, so
# over a long clip it walks off-frame at the start/end.
_CAM_EYE = [4.0, -4.5, 2.4]
_CAM_TARGET = [0.0, 0.0, 0.6]

parser = argparse.ArgumentParser(description="Pilot the deer (animation + motion) in Isaac Sim.")
parser.add_argument("--usd", default=str(DEFAULT_USD))
parser.add_argument("--clip", default="Walk", help="Animation clip name to play.")
parser.add_argument("--scale", type=float, default=0.0, help="Scale (0 = real-world).")
parser.add_argument("--speed", type=float, default=1.0, help="Forward speed (m/s).")
parser.add_argument("--heading", type=float, default=_HEADING_DEG, help="Yaw (deg) to face +X.")
parser.add_argument("--record", action="store_true", help="Capture a frame sequence.")
parser.add_argument("--fps", type=int, default=30, help="Capture frame rate.")
parser.add_argument("--seconds", type=float, default=7.5, help="Recording length (s).")
parser.add_argument("--windowed", action="store_true")
parser.add_argument("--screenshot", default=str(OUT / "deer_pilot.png"))
args = parser.parse_args()

from isaacsim import SimulationApp  # noqa: E402

simulation_app = SimulationApp({"headless": not args.windowed})

import omni.timeline  # noqa: E402
import omni.usd  # noqa: E402
from isaacsim.core.api import World  # noqa: E402
from isaacsim.core.utils.stage import add_reference_to_stage  # noqa: E402
from isaacsim.core.utils.viewports import set_camera_view  # noqa: E402
from pxr import Gf, UsdGeom, UsdLux, UsdSkel  # noqa: E402


def _real_world_scale(usd_path: str, override: float) -> float:
    """Source models are oversized; scale per platform. The factor lives in
    assets/generated/metadata/<animal>.json (scale_to_meters)."""
    if override > 0:
        return override
    meta = REPO / "assets/generated/metadata" / f"{Path(usd_path).stem}.json"
    return float(json.loads(meta.read_text())["scale_to_meters"]) if meta.exists() else 1.0


def _apply_scale(stage, prim_path: str, s: float) -> None:
    """Set the deer's scale to real-world size. add_reference_to_stage already authors an
    xformOp:scale, so set it in place rather than adding a second one."""
    xform = UsdGeom.Xformable(stage.GetPrimAtPath(prim_path))
    for op in xform.GetOrderedXformOps():
        if op.GetOpName() == "xformOp:scale":
            op.Set(Gf.Vec3f(s, s, s))
            return
    xform.AddScaleOp().Set(Gf.Vec3f(s, s, s))


def _aim_light(stage, path: str, emission) -> None:
    """A DistantLight shines down its local -Z; orient it (look-at) to emit along `emission`."""
    light = UsdLux.DistantLight.Define(stage, path)
    light.CreateIntensityAttr(3000.0)
    m = Gf.Matrix4d()
    m.SetLookAt(Gf.Vec3d(0, 0, 0), Gf.Vec3d(*emission), Gf.Vec3d(0, 0, 1))
    xf = UsdGeom.Xformable(light)
    xf.ClearXformOpOrder()
    xf.AddTransformOp().Set(m.GetInverse())


def _bind_clip(stage, clip: str):
    """Bind the named SkelAnimation as the active animation source. Returns its prim."""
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
    return chosen


def _clip_seconds(prim, tps: float):
    """Return the (start, span) of a SkelAnimation prim in seconds, or None."""
    if prim is None:
        return None
    samples = UsdSkel.Animation(prim).GetRotationsAttr().GetTimeSamples()
    if not samples:
        return None
    return min(samples) / tps, (max(samples) - min(samples)) / tps


def _scrub(timeline, t: float, clip) -> None:
    """Set the timeline time, looping within the clip's own range so the walk repeats for the
    whole capture instead of holding its last pose (set_looping is unreliable headless)."""
    if clip and clip[1] > 0:
        start, span = clip
        timeline.set_current_time(start + (t % span))
    else:
        timeline.set_current_time(t)


def _set_x(stage, x: float) -> None:
    """Move the rig (and thus the deer) to x metres along +X."""
    xform = UsdGeom.Xformable(stage.GetPrimAtPath(RIG))
    for op in xform.GetOrderedXformOps():
        if op.GetOpType() == UsdGeom.XformOp.TypeTranslate:
            op.Set(Gf.Vec3d(x, 0.0, 0.0))
            return
    xform.AddTranslateOp().Set(Gf.Vec3d(x, 0.0, 0.0))


def _capture(path: Path) -> None:
    import omni.kit.viewport.utility as vp

    # Set the camera, render the frame, capture it, then flush to disk.
    set_camera_view(eye=_CAM_EYE, target=_CAM_TARGET)
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        simulation_app.update()
    vp.capture_viewport_to_file(vp.get_active_viewport(), str(path))
    for _ in range(2):
        simulation_app.update()


def main() -> None:
    world = World(stage_units_in_meters=1.0)
    world.scene.add_default_ground_plane()
    stage = omni.usd.get_context().get_stage()

    UsdGeom.Xform.Define(stage, RIG)
    add_reference_to_stage(usd_path=args.usd, prim_path=DEER)
    _apply_scale(stage, DEER, _real_world_scale(args.usd, args.scale))
    rig = UsdGeom.Xformable(stage.GetPrimAtPath(RIG))
    rig.AddTranslateOp().Set(Gf.Vec3d(0.0, 0.0, 0.0))  # order: translate then heading
    rig.AddRotateZOp().Set(args.heading)
    _aim_light(stage, "/World/Light", _LIGHT_EMISSION)

    chosen = _bind_clip(stage, args.clip)
    print(f"[animasim] bound animation: {chosen.GetPath() if chosen else None}")

    world.reset()
    timeline = omni.timeline.get_timeline_interface()
    tps = stage.GetTimeCodesPerSecond() or 24.0
    clip = _clip_seconds(chosen, tps)
    # We scrub the timeline per frame (deterministic capture) rather than play() it.
    timeline.stop()

    if args.windowed:
        # Interactive: actually drive the deer forward along +X (orbit the live viewport).
        set_camera_view(eye=_CAM_EYE, target=_CAM_TARGET)
        i = 0
        while simulation_app.is_running():
            t = i / 60.0
            _scrub(timeline, t, clip)
            _set_x(stage, args.speed * t)
            world.step(render=True)
            i += 1
        return

    # Warm up the renderer and pre-place the deer at the recording's start so the first
    # captured frame is clean (settled, in position).
    if args.record:
        _set_x(stage, args.speed * (0 - args.seconds / 2))
    set_camera_view(eye=_CAM_EYE, target=_CAM_TARGET)
    for _ in range(40):
        simulation_app.update()

    # Capture the walk: the deer translates across the fixed framing, starting half the path
    # back so the crossing is centred.
    if args.record:
        frames = OUT / "frames"
        for old in frames.glob("deer_pilot_*.png"):
            old.unlink()
        n = int(args.fps * args.seconds)
        for f in range(n):
            t = f / args.fps
            _scrub(timeline, t, clip)
            _set_x(stage, args.speed * (t - args.seconds / 2))
            _capture(frames / f"deer_pilot_{f:04d}.png")
        print(f"[animasim] recorded {n} frames -> {frames}")
    else:
        _scrub(timeline, 1.0, clip)  # a clear mid-stride pose, one second into the walk
        _set_x(stage, 0.0)
        _capture(Path(args.screenshot))


if __name__ == "__main__":
    main()
    simulation_app.close()
