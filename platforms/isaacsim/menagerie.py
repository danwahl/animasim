"""Render the 12-animal AnimaSim menagerie in Isaac Sim — all 12 walking together.

Same animal lineup as ``platforms/mujoco/menagerie.py`` (the MuJoCo grid, just rotated
so that with deer facing +X — the pilot's walking direction — stag sits at deer's
body-left and husky directly ahead). Each animal is referenced under its own rig Xform
(the 12 don't share Skeletons in spite of the shared clip roster) and bound to Walk
independently. In ``--record`` mode the whole herd translates along +X together, so
Walk's cyclic gait carries the gif loop cleanly.

Each animal's Walk clip is rebaked at scene-compose time so that N cycles fit in the
gif's loop duration, with N derived from body length (smaller body → more cycles → legs
visibly faster). Without this, every animal's clip plays at the same single-cycle pace
on the shared timeline, which (a) looks unnatural for the small canines and (b) clips
mid-cycle for animals whose native span doesn't divide the loop period (alpaca's 1.5s
vs. the 1.167s of the other hoofed clips).

    ./run.sh menagerie               # headless still
    ./run.sh menagerie --record      # also write menagerie.mp4 / menagerie.gif
    ./run.sh menagerie --windowed    # interactive
"""

import argparse
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "platforms/isaacsim/out"

# MuJoCo's 4x3 menagerie grid, remapped so that with deer facing +X (the pilot's
# walking direction) the layout still reads as "stag on deer's left, husky in front":
# the MuJoCo row axis (back-to-front) becomes Isaac's X axis (deer's body-back to
# body-front), and the MuJoCo column axis becomes Isaac's Y axis (body-right to
# body-left). The animal order matches platforms/mujoco/menagerie.py row-by-row.
PLACEMENTS = (
    # behind deer (x=-2.5): big hoofed
    ("horse",       -2.5,  +1.0),
    ("horse_white", -2.5,   0.0),
    ("bull",        -2.5,  -1.0),
    ("cow",         -2.5,  -2.0),
    # deer's row (x=0): stag is at body-left (+Y), the others at body-right
    ("stag",          0.0,  +1.0),
    ("deer",          0.0,   0.0),
    ("alpaca",        0.0,  -1.0),
    ("donkey",        0.0,  -2.0),
    # in front of deer (x=+1.5): canines, husky directly ahead
    ("wolf",        +1.5,  +1.0),
    ("husky",       +1.5,   0.0),
    ("shibainu",    +1.5,  -1.0),
    ("fox",         +1.5,  -2.0),
)
CLIP = "Walk"

# Walk cycle period derived from a "no foot slide" assumption: one cycle of the Walk
# clip covers one stride, and a stride is a fixed fraction of body length. So
#     cycle_period = STRIDE_FACTOR * body_length / walking_speed
# Smaller bodies → shorter cycles, and the user-tunable ``--speed`` scales the whole
# herd uniformly. STRIDE_FACTOR≈0.5 (a half-body-length stride per cycle) lines up
# with Alexander's quadruped-locomotion biomechanics for walking gaits.
STRIDE_FACTOR = 0.524
BODY_LENGTH_M = {
    "alpaca": 1.33, "bull": 2.86, "cow": 2.64, "deer": 1.56, "donkey": 1.68,
    "fox": 0.93, "horse": 2.44, "horse_white": 2.44, "husky": 0.96,
    "shibainu": 0.71, "stag": 1.90, "wolf": 1.57,
}

# Pilot's camera: deer-at-origin 3/4 front-right framing. The grid is centred roughly
# under the same lookat, so the same camera covers all 12 with room to spare.
_CAM_EYE = [4.0, -4.5, 2.4]
_CAM_TARGET = [0.0, 0.0, 0.6]
_LIGHT_EMISSION = (-1.0, 1.0, -1.6)
# At rest the converted USDs face -Y; +90deg about Z turns them to face +X (the herd's
# march direction). From deer's body-frame, stag at (0, +1) is body-left and husky at
# (+1.5, 0) is body-front.
_HEADING_DEG = 90.0

parser = argparse.ArgumentParser(description="Render the AnimaSim menagerie in Isaac Sim.")
parser.add_argument("--time", type=float, default=0.5, help="Timeline time (s) for the still.")
parser.add_argument("--record", action="store_true", help="Capture a frame sequence.")
parser.add_argument("--fps", type=int, default=30, help="Capture frame rate.")
parser.add_argument("--seconds", type=float, default=8.0, help="Recording length (s).")
parser.add_argument("--speed", type=float, default=0.7, help="March speed along +X (m/s).")
parser.add_argument("--windowed", action="store_true")
parser.add_argument("--screenshot", default=str(OUT / "menagerie.png"))
args = parser.parse_args()

from isaacsim import SimulationApp  # noqa: E402

simulation_app = SimulationApp({"headless": not args.windowed})

import omni.timeline  # noqa: E402
import omni.usd  # noqa: E402
from isaacsim.core.api import World  # noqa: E402
from isaacsim.core.utils.stage import add_reference_to_stage  # noqa: E402
from isaacsim.core.utils.viewports import set_camera_view  # noqa: E402
from pxr import Gf, UsdGeom, UsdLux, UsdSkel  # noqa: E402


def _aim_light(stage, path: str, emission) -> None:
    """DistantLight emits along its local -Z; orient it (look-at) to shine along `emission`."""
    light = UsdLux.DistantLight.Define(stage, path)
    light.CreateIntensityAttr(3000.0)
    m = Gf.Matrix4d()
    m.SetLookAt(Gf.Vec3d(0, 0, 0), Gf.Vec3d(*emission), Gf.Vec3d(0, 0, 1))
    xf = UsdGeom.Xformable(light)
    xf.ClearXformOpOrder()
    xf.AddTransformOp().Set(m.GetInverse())


def _iter_subtree(prim):
    yield prim
    for child in prim.GetChildren():
        yield from _iter_subtree(child)


def _bind_clip_under(stage, root_path: str, clip_name: str):
    """Bind SkelAnimation `clip_name` to SkelRoot/Skeleton prims under `root_path` only.
    Returns the chosen anim prim (or None) so the caller can read its time span."""
    root = stage.GetPrimAtPath(root_path)
    if not root.IsValid():
        return None
    anim = None
    for prim in _iter_subtree(root):
        if prim.IsA(UsdSkel.Animation):
            if prim.GetName() == clip_name:
                anim = prim
                break
            anim = anim or prim
    if anim is None:
        return None
    for prim in _iter_subtree(root):
        if prim.IsA(UsdSkel.Root) or prim.IsA(UsdSkel.Skeleton):
            UsdSkel.BindingAPI.Apply(prim).CreateAnimationSourceRel().SetTargets(
                [anim.GetPath()]
            )
    return anim


def _scrub(timeline, t: float, loop_t: float) -> None:
    """Set the timeline time, looping within [0, loop_t] seconds (the duration the
    rebaked Walk overrides cover). set_looping is unreliable headless, so we modulo
    explicitly."""
    timeline.set_current_time(t % loop_t if loop_t > 0 else t)


def _set_pos(stage, rig_path: str, x: float, y: float) -> None:
    """Update the rig's translate op in place."""
    xform = UsdGeom.Xformable(stage.GetPrimAtPath(rig_path))
    for op in xform.GetOrderedXformOps():
        if op.GetOpType() == UsdGeom.XformOp.TypeTranslate:
            op.Set(Gf.Vec3d(x, y, 0.0))
            return


def _walk_cycles(animal: str, loop_t: float, walking_speed: float) -> int:
    """Number of Walk cycles for `animal` to fit in `loop_t` seconds, computed from
    its body length and the herd's walking speed via STRIDE_FACTOR so that one cycle
    covers a body-length-proportional stride at the given speed (no foot slide)."""
    period = STRIDE_FACTOR * BODY_LENGTH_M[animal] / max(walking_speed, 1e-6)
    return max(1, round(loop_t / period))


def _rebake_walk_to_loop(walk_prim, n_cycles: int, loop_t: float, tps: float) -> None:
    """Override the SkelAnimation's time-sampled attributes so that the original
    one-cycle clip repeats `n_cycles` times across [0, loop_t*tps] in stage TC.

    Reads original values via USD's built-in interp *before* authoring any overrides,
    so each read sees the source clip. After authoring, the SkelAnimation effectively
    is a stage-time-coded N-cycle loop, scrub-friendly with no per-animal layer offset
    or per-frame joint-pose authoring needed."""
    if n_cycles <= 0 or loop_t <= 0:
        return
    total_loop_tc = loop_t * tps
    cycle_tc = total_loop_tc / n_cycles
    for attr_name in ("rotations", "translations", "scales"):
        attr = walk_prim.GetAttribute(attr_name)
        if not attr or not attr.IsValid():
            continue
        original = sorted(attr.GetTimeSamples())
        if not original:
            continue
        max_tc = original[-1]
        # Pre-compute every override value before authoring any of them, so the reads
        # use the original samples (not values we just authored).
        overrides = []
        for stage_tc in range(int(total_loop_tc) + 1):
            phase = (stage_tc % cycle_tc) / cycle_tc
            overrides.append((float(stage_tc), attr.Get(phase * max_tc)))
        for stage_tc, value in overrides:
            attr.Set(value, time=stage_tc)


def main() -> None:
    world = World(stage_units_in_meters=1.0)
    world.scene.add_default_ground_plane()
    stage = omni.usd.get_context().get_stage()

    grid = list(PLACEMENTS)

    UsdGeom.Xform.Define(stage, "/World/Menagerie")
    for animal, x, y in grid:
        rig_path = f"/World/Menagerie/{animal}"
        UsdGeom.Xform.Define(stage, rig_path)
        usd_path = REPO / "assets/generated/usd/animals" / animal / f"{animal}.usd"
        add_reference_to_stage(usd_path=str(usd_path), prim_path=f"{rig_path}/Asset")
        rig = UsdGeom.Xformable(stage.GetPrimAtPath(rig_path))
        rig.AddTranslateOp().Set(Gf.Vec3d(x, y, 0.0))
        rig.AddRotateZOp().Set(_HEADING_DEG)

    _aim_light(stage, "/World/Light", _LIGHT_EMISSION)

    # Bind Walk per animal, then rebake each animal's Walk to its body-prop cycle count
    # within the gif's loop duration. After this, every animal's SkelAnimation has stage-
    # time-coded samples covering [0, loop_t*tps], so a single global timeline scrub
    # makes every animal cycle independently at its own rate.
    loop_t = args.seconds
    tps = stage.GetTimeCodesPerSecond() or 24.0
    for animal, _x, _y in grid:
        prim = _bind_clip_under(stage, f"/World/Menagerie/{animal}", CLIP)
        if prim is not None:
            n = _walk_cycles(animal, loop_t, args.speed)
            _rebake_walk_to_loop(prim, n, loop_t, tps)

    world.reset()
    timeline = omni.timeline.get_timeline_interface()
    timeline.stop()

    set_camera_view(eye=_CAM_EYE, target=_CAM_TARGET)
    for _ in range(40):  # warm the renderer + let the bindings resolve
        simulation_app.update()

    def _march(dx: float) -> None:
        """Translate every animal by dx along +X (the herd's forward direction)."""
        for animal, x, y in grid:
            _set_pos(stage, f"/World/Menagerie/{animal}", x + dx, y)

    if args.windowed:
        i = 0
        while simulation_app.is_running():
            t = i / 60.0
            _scrub(timeline, t, loop_t)
            _march(args.speed * t)
            simulation_app.update()
            i += 1
        return

    import omni.kit.viewport.utility as vp

    if args.record:
        frames = OUT / "frames"
        frames.mkdir(parents=True, exist_ok=True)
        for old in frames.glob("menagerie_*.png"):
            old.unlink()
        # Bias the march toward the "back" half of the path so the smaller animals
        # (which sit ahead of the rest of the herd along +X) stay in frame instead of
        # walking past the camera by the end of the gif. At t=0 the herd is at
        # START_BIAS * walk_distance behind its rest grid; at t=seconds it ends at
        # (1-START_BIAS) * walk_distance ahead.
        START_BIAS = 0.75
        start_offset = -args.speed * args.seconds * START_BIAS
        _march(start_offset)
        for _ in range(20):  # let the new starting pose settle
            simulation_app.update()
        n = int(args.fps * args.seconds)
        for f in range(n):
            t = f / args.fps
            _scrub(timeline, t, loop_t)
            _march(start_offset + args.speed * t)
            for _ in range(2):
                simulation_app.update()
            png_path = str(frames / f"menagerie_{f:04d}.png")
            vp.capture_viewport_to_file(vp.get_active_viewport(), png_path)
            for _ in range(2):
                simulation_app.update()
        print(f"[animasim] recorded {n} frames -> {frames}")
        return

    timeline.set_current_time(args.time)
    out = Path(args.screenshot)
    out.parent.mkdir(parents=True, exist_ok=True)
    vp.capture_viewport_to_file(vp.get_active_viewport(), str(out))
    for _ in range(60):  # flush the capture
        simulation_app.update()
    print(f"[animasim] menagerie -> {out}")


if __name__ == "__main__":
    main()
    simulation_app.close()
