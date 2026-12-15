"""Run the injury calibration cases (``animasim.calibration``) in Isaac Sim (PhysX), for each
animal. Run inside the container via ``run.sh calibrate [animal ...] [--record]``.

Prints each case's reading against its load and writes the table to
``out/calibration.json``. ``--record`` also renders each case to ``out/calibration/``, as
GIFs: the container has no ffmpeg. PhysX runs on the CPU with its default solver (TGS), at
the timestep ``calibration.timestep`` gives the animal. Every collider's contact offset is
2% of the animal's smallest dimension, and its rest offset 0: PhysX's default offset (2 cm)
is larger than a small animal.

The adapter is ``contacts``: PhysX's contact report on a body as ``injury.Contact``s.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

parser = argparse.ArgumentParser(description="Injury calibration in Isaac Sim.")
parser.add_argument("animals", nargs="*")
parser.add_argument("--record", action="store_true")
args = parser.parse_args()

from isaacsim import SimulationApp  # noqa: E402

app = SimulationApp({"headless": True})

import carb  # noqa: E402
import numpy as np  # noqa: E402
import omni.usd  # noqa: E402
from isaacsim.core.api import World  # noqa: E402
from isaacsim.core.prims import RigidPrim  # noqa: E402
from omni.physx import get_physx_simulation_interface  # noqa: E402
from pxr import Gf, PhysicsSchemaTools, PhysxSchema, Sdf, UsdGeom, UsdLux, UsdPhysics  # noqa: E402
from scipy.spatial import ConvexHull  # noqa: E402

from animasim import calibration, config, injury  # noqa: E402
from animasim.calibration import Case  # noqa: E402


def contacts(headers, data, body: str, dt: float) -> list[injury.Contact]:
    """A step's contact report on a body, each point with the impulse on it. PhysX's normal
    points from actor1 to actor0 and its impulse acts on actor0. Bodies are named by their
    path under ``/World``: the ground is ``"ground"``."""
    out = []
    for h in headers:
        a = str(PhysicsSchemaTools.intToSdfPath(h.actor0))
        b = str(PhysicsSchemaTools.intToSdfPath(h.actor1))
        if body not in (a, b):
            continue
        other = b if a == body else a
        sign = 1.0 if a == body else -1.0
        name = other.removeprefix("/World/")
        start, count = int(h.contact_data_offset), int(h.num_contact_data)
        for p in data[start : start + count]:
            at, n, j = (np.array(v, dtype=float)[:3] for v in (p.position, p.normal, p.impulse))
            out.append(injury.Contact(name, at, n, sign * j))
    return out


def centroid(points: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """A convex hull's centre of volume."""
    o = points.mean(axis=0)
    a, b, c = (points[faces[:, k]] - o for k in range(3))
    volume = np.abs(np.einsum("ij,ij->i", a, np.cross(b, c)))
    return o + (volume[:, None] * (a + b + c) / 4).sum(axis=0) / volume.sum()


def collider(prim, offset: float) -> None:
    UsdPhysics.CollisionAPI.Apply(prim)
    physx = PhysxSchema.PhysxCollisionAPI.Apply(prim)
    physx.CreateContactOffsetAttr(offset)
    physx.CreateRestOffsetAttr(0.0)


def rigid(stage, path: str, mass: float, com=None, gravity: bool = True):
    xform = UsdGeom.Xform.Define(stage, path)
    prim = xform.GetPrim()
    UsdPhysics.RigidBodyAPI.Apply(prim)
    mass_api = UsdPhysics.MassAPI.Apply(prim)
    mass_api.CreateMassAttr(mass)
    if com is not None:
        mass_api.CreateCenterOfMassAttr(Gf.Vec3f(*map(float, com)))
    if not gravity:
        PhysxSchema.PhysxRigidBodyAPI.Apply(prim).CreateDisableGravityAttr(True)
    return xform


def build(stage, animal, case: Case, t: injury.Thresholds) -> np.ndarray:
    """The case's scene on a new stage; returns the animal's centre of mass in its frame."""
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    scene = UsdPhysics.Scene.Define(stage, "/World/physics")
    scene.CreateGravityDirectionAttr(Gf.Vec3f(0, 0, -1))
    scene.CreateGravityMagnitudeAttr(injury.GRAVITY)
    PhysxSchema.PhysxSceneAPI.Apply(scene.GetPrim()).CreateEnableCCDAttr(False)
    points = calibration.body(animal)
    offset = 0.02 * float(np.ptp(points, axis=0).min())
    ground = UsdGeom.Plane.Define(stage, "/World/ground")
    ground.CreateAxisAttr("Z")
    ground.CreateWidthAttr(20.0)  # seen; it collides as an infinite plane at any size
    ground.CreateLengthAttr(20.0)
    ground.CreateDisplayColorAttr([Gf.Vec3f(0.6, 0.6, 0.6)])
    UsdLux.DistantLight.Define(stage, "/World/sun").CreateIntensityAttr(1500.0)
    UsdLux.DomeLight.Define(stage, "/World/sky").CreateIntensityAttr(300.0)
    collider(ground.GetPrim(), offset)

    hull = ConvexHull(points)
    faces = hull.simplices.copy()  # wound outward, for rendering
    a, b, c = (points[faces[:, k]] for k in range(3))
    inward = np.einsum("ij,ij->i", np.cross(b - a, c - a), hull.equations[:, :3]) < 0
    faces[inward] = faces[inward][:, ::-1]
    com = centroid(points, faces)
    rigid(stage, "/World/animal", t.mass, com)
    mesh = UsdGeom.Mesh.Define(stage, "/World/animal/hull")
    mesh.CreatePointsAttr([Gf.Vec3f(*map(float, p)) for p in points])
    mesh.CreateFaceVertexCountsAttr([3] * len(faces))
    mesh.CreateFaceVertexIndicesAttr([int(i) for i in faces.ravel()])
    mesh.CreateDisplayColorAttr([Gf.Vec3f(0.8, 0.7, 0.5)])
    mesh.CreateSubdivisionSchemeAttr("none")
    collider(mesh.GetPrim(), offset)
    UsdPhysics.MeshCollisionAPI.Apply(mesh.GetPrim()).CreateApproximationAttr("convexHull")
    report = PhysxSchema.PhysxContactReportAPI.Apply(stage.GetPrimAtPath("/World/animal"))
    report.CreateThresholdAttr(0.0)

    for part in calibration.layout(animal, case, t):
        path = f"/World/{part.name}"
        body = rigid(stage, path, part.mass, gravity=part.push is None)
        body.AddTranslateOp().Set(Gf.Vec3d(*map(float, part.pos)))
        cube = UsdGeom.Cube.Define(stage, f"{path}/box")
        cube.CreateSizeAttr(2.0)
        cube.AddScaleOp().Set(Gf.Vec3f(*map(float, part.half)))
        color = (0.8, 0.3, 0.2) if part.push is None else (0.3, 0.4, 0.8)
        cube.CreateDisplayColorAttr([Gf.Vec3f(*color)])
        collider(cube.GetPrim(), offset)
        if part.push is None:
            continue
        axis = "XYZ"[int(np.flatnonzero(part.push)[0])]
        joint = UsdPhysics.PrismaticJoint.Define(stage, f"{path}/slide")
        joint.CreateBody1Rel().SetTargets([Sdf.Path(path)])
        joint.CreateAxisAttr(axis)
        joint.CreateLocalPos0Attr(Gf.Vec3f(*map(float, part.pos)))
        drive = UsdPhysics.DriveAPI.Apply(joint.GetPrim(), "linear")
        drive.CreateTypeAttr("force")
        drive.CreateStiffnessAttr(0.0)
        drive.CreateDampingAttr(part.damping)
        force = PhysxSchema.PhysxForceAPI.Apply(stage.GetPrimAtPath(path))
        force.CreateForceAttr(Gf.Vec3f(*map(float, part.push * part.force)))
        force.CreateWorldFrameEnabledAttr(True)
        force.CreateModeAttr("force")
    return com


def run(animal, case: Case, record: Path | None = None, mass: float | None = None) -> dict:
    """One case: build it, simulate it, score every physics step, and check the records.
    ``record`` renders it to that video; ``mass`` overrides the animal's."""
    t = injury.thresholds(animal, mass)
    dt = calibration.timestep(t.mass)
    omni.usd.get_context().new_stage()
    World.clear_instance()
    stage = omni.usd.get_context().get_stage()
    com = build(stage, animal, case, t)
    world = World(physics_dt=dt, rendering_dt=dt, stage_units_in_meters=1.0, backend="numpy")
    names = ["animal"] + [p.name for p in calibration.layout(animal, case, t)]
    view = RigidPrim([f"/World/{n}" for n in names], name="bodies")
    world.scene.add(view)
    world.reset()
    coms = np.vstack([com] + [np.zeros(3)] * (len(names) - 1))

    def states() -> dict[str, injury.Body]:
        positions, quats = view.get_world_poses()
        velocities = view.get_velocities()
        out = {}
        for k, name in enumerate(names):
            w, x, y, z = quats[k]
            rot = np.array(Gf.Matrix3d(Gf.Quatd(float(w), float(x), float(y), float(z))))
            centre = positions[k] + coms[k] @ rot  # Gf matrices act on row vectors
            out[name] = injury.Body(centre, velocities[k, :3], velocities[k, 3:])
        return out

    reported = []
    sub = get_physx_simulation_interface().subscribe_contact_report_events(
        lambda headers, data: reported.append((list(headers), list(data)))
    )
    scorer, records, frames = injury.Scorer(t), [], []
    before = states()
    camera = _camera(before["animal"].com, calibration.body(animal)) if record else None
    every = max(1, round(1 / 30 / dt))
    for step in range(round(calibration.seconds(case, t) / dt)):
        reported.clear()
        world.step(render=camera is not None and step % every == 0)
        if camera is not None and step % every == 0:
            frames.append(np.asarray(camera.get_data())[..., :3])
        after = states()
        found = [c for h, d in reported for c in contacts(h, d, "/World/animal", dt)]
        others = [n for n in names if n != "animal"]
        records += scorer.step(
            dt,
            found,
            before["animal"],
            after["animal"],
            {n: before[n] for n in others},
            {n: after[n] for n in others},
        )
        before = after
    records += scorer.close()
    del sub  # unsubscribes
    world.stop()
    if camera is not None:
        camera.detach()
        _save([f for f in frames if f.size], record)
    return {"animal": animal.name, "dt": dt, **calibration.check(case, t, records)}


APERTURE = 20.955  # mm, Isaac's default camera's width


def _camera(centre, points, azimuth=60.0, elevation=-20.0):
    """An RGB annotator on a camera at the body's centre, as MuJoCo's recordings place theirs:
    4 body radii away, turned ``azimuth`` about z and tilted ``elevation``."""
    import omni.replicator.core as rep

    distance = 4 * np.linalg.norm(points - points.mean(axis=0), axis=1).max()
    az, el = np.radians(azimuth), np.radians(elevation)
    forward = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
    eye = centre - distance * forward
    camera = rep.create.camera(
        position=tuple(map(float, eye)),
        look_at=tuple(map(float, centre)),
        clipping_range=(distance / 100, distance * 100),
        horizontal_aperture=APERTURE,
        focal_length=APERTURE * 0.75 / (2 * np.tan(np.radians(22.5))),  # 45 degrees tall, as theirs
    )
    rgb = rep.AnnotatorRegistry.get_annotator("rgb")
    rgb.attach([rep.create.render_product(camera, (640, 480))])
    return rgb


def _save(frames, path: Path) -> None:
    import imageio.v3 as iio

    path.parent.mkdir(parents=True, exist_ok=True)
    iio.imwrite(path, np.stack(frames), duration=1000 / 30, loop=0)


def main() -> None:
    carb.settings.get_settings().set_bool("/physics/disableContactProcessing", False)
    rows = []
    out = HERE / "out"
    for name in args.animals or [a.name for a in config._ANIMALS]:
        for case in calibration.CASES:
            video = out / "calibration" / f"{name}-{case.name.replace(' x', '-')}.gif"
            row = run(config.get(name), case, video if args.record else None)
            rows.append(row)
            ratio = f"{row['ratio']:.2f}" if row["ratio"] is not None else "-"
            print(
                f"[calibrate] {'ok  ' if row['ok'] else 'FAIL'} {name:8s} {row['case']:10s} "
                f"load {row['load']:10.4g}  read {row['reading']:10.4g}  ratio {ratio:>5s}  "
                f"injured {row['cause'] or '-'}",
                flush=True,
            )
    out.mkdir(exist_ok=True)
    (out / "calibration.json").write_text(json.dumps(rows, indent=1) + "\n")


main()
app.close()
