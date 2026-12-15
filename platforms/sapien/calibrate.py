"""Run the injury calibration cases (``animasim.calibration``) in SAPIEN, for each animal:

    uv run --with sapien python platforms/sapien/calibrate.py [animal ...]

Prints each case's reading against its load and writes the table to
``out/calibration.json``. SAPIEN's PhysX runs on the CPU with TGS, at the timestep
``calibration.timestep`` gives the animal, with PhysX's default material (friction 0.5, no
restitution). As in Isaac Sim, every collider's contact offset is 2% of the animal's smallest
dimension and its rest offset 0. A plate is the link of a fixed articulation, sliding on a
prismatic joint whose drive damping holds its approach to ``PRESS_SPEED`` (implicit, where a
body's linear damping is explicit and stops the rat's plate dead), pushed by a force each
step. No body sleeps: a plate creeping at ``PRESS_SPEED`` would.

The adapter is ``contacts`` and ``state``: SAPIEN's contacts on a body as
``injury.Contact``s, and a body's centre of mass and velocities.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import sapien
import sapien.physx as px
from scipy.spatial import ConvexHull

from animasim import calibration, config, injury
from animasim.calibration import Case

HERE = Path(__file__).resolve().parent


def state(body: px.PhysxRigidDynamicComponent) -> injury.Body:
    """A body's centre of mass and its velocity and angular velocity (world)."""
    com = (body.entity_pose * body.cmass_local_pose).p
    return injury.Body(
        np.array(com, float),
        np.array(body.linear_velocity, float),
        np.array(body.angular_velocity, float),
    )


def contacts(scene: sapien.Scene, body: px.PhysxRigidDynamicComponent) -> list[injury.Contact]:
    """The last step's contacts on a body, each point with the impulse on it. SAPIEN's
    impulse acts on ``bodies[0]``. A body is its entity's name (SAPIEN's ground is
    ``"ground"``), or ``body<id>`` if unnamed."""
    out = []
    for contact in scene.get_contacts():
        a, b = contact.bodies
        if body not in (a, b) or a is b:
            continue
        other = b if a is body else a
        sign = 1.0 if a is body else -1.0
        name = other.entity.name or f"body{other.entity.per_scene_id}"
        for p in contact.points:
            at, n, j = (np.array(v, float) for v in (p.position, p.normal, p.impulse))
            out.append(injury.Contact(name, at, n, sign * j))
    return out


def _shape(vertices, mass: float, offset: float) -> px.PhysxCollisionShapeConvexMesh:
    shape = px.PhysxCollisionShapeConvexMesh(
        np.asarray(vertices, np.float32), np.ones(3, np.float32), px.PhysxMaterial(0.5, 0.5, 0.0)
    )
    shape.set_density(mass / ConvexHull(vertices).volume)
    shape.set_contact_offset(offset)
    shape.set_rest_offset(0.0)
    return shape


def _body(scene, name: str, vertices, mass: float, offset: float, at=(0.0, 0.0, 0.0)):
    entity = sapien.Entity()
    entity.name = name
    body = px.PhysxRigidDynamicComponent()
    body.attach(_shape(vertices, mass, offset))
    body.set_sleep_threshold(0.0)
    entity.add_component(body)
    entity.set_pose(sapien.Pose(np.asarray(at, float)))
    scene.add_entity(entity)
    return body


def build(animal, case: Case, t: injury.Thresholds, dt: float):
    """The case's scene: the animal on the ground and the case's boxes (``layout``), with each
    plate's push (force vector) and the bodies by name."""
    scene = sapien.Scene([px.PhysxCpuSystem()])  # physics alone: no render system, no GPU
    scene.set_timestep(dt)
    points = calibration.body(animal)
    offset = 0.02 * float(np.ptp(points, axis=0).min())
    ground = scene.add_ground(0.0, render=False, material=px.PhysxMaterial(0.5, 0.5, 0.0))
    for shape in ground.find_component_by_type(px.PhysxRigidStaticComponent).collision_shapes:
        shape.set_contact_offset(offset)
        shape.set_rest_offset(0.0)
    bodies = {"animal": _body(scene, "animal", points, t.mass, offset)}
    pushes = {}
    corners = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float)
    for part in calibration.layout(animal, case, t):
        if part.push is None:
            bodies[part.name] = _body(
                scene, part.name, corners * part.half, part.mass, offset, part.pos
            )
        else:
            bodies[part.name] = _plate(scene, part, offset)
            pushes[part.name] = part.push * part.force
    return scene, bodies, pushes


def _plate(scene, part: calibration.Part, offset: float) -> px.PhysxArticulationLinkComponent:
    """A plate on a prismatic joint along its push, from a fixed root, with gravity off."""
    # The joint slides along its frame's x: turn x onto the push's axis.
    axis = int(np.flatnonzero(part.push)[0])
    turn = [[1, 0, 0, 0], [0.7071068, 0, 0, 0.7071068], [0.7071068, 0, -0.7071068, 0]][axis]
    builder = scene.create_articulation_builder()
    root = builder.create_link_builder()
    root.set_name(f"{part.name}_root")
    link = builder.create_link_builder(root)
    link.set_name(part.name)
    link.set_joint_name(part.name)
    link.set_joint_properties(
        "prismatic",
        limits=[[-np.inf, np.inf]],
        pose_in_parent=sapien.Pose(np.asarray(part.pos, float), turn),
        pose_in_child=sapien.Pose([0, 0, 0], turn),
        friction=0.0,
        damping=0.0,
    )
    link.add_box_collision(
        half_size=np.asarray(part.half, float),
        material=px.PhysxMaterial(0.5, 0.5, 0.0),
        density=part.mass / np.prod(2 * np.asarray(part.half)),
    )
    articulation = builder.build(fix_root_link=True)
    plate = articulation.find_link_by_name(part.name)
    plate.set_disable_gravity(True)
    for shape in plate.collision_shapes:
        shape.set_contact_offset(offset)
        shape.set_rest_offset(0.0)
    articulation.get_active_joints()[0].set_drive_property(0.0, part.damping, 1e12, "force")
    articulation.set_sleep_threshold(0.0)
    return plate


def run(animal, case: Case, mass: float | None = None) -> dict:
    """One case: build it, simulate it, score every physics step, and check the records.
    ``mass`` overrides the animal's."""
    t = injury.thresholds(animal, mass)
    dt = calibration.timestep(t.mass)
    scene, bodies, pushes = build(animal, case, t, dt)
    animal_body, others = bodies["animal"], {n: b for n, b in bodies.items() if n != "animal"}
    scorer, records = injury.Scorer(t), []
    for _ in range(round(calibration.seconds(case, t) / dt)):
        before = state(animal_body)
        others_before = {n: state(b) for n, b in others.items()}
        for name, force in pushes.items():
            bodies[name].add_force_torque(force, np.zeros(3))
        scene.step()
        records += scorer.step(
            dt,
            contacts(scene, animal_body),
            before,
            state(animal_body),
            others_before,
            {n: state(b) for n, b in others.items()},
        )
    records += scorer.close()
    return {"animal": animal.name, "dt": dt, **calibration.check(case, t, records)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("animals", nargs="*", default=[a.name for a in config._ANIMALS])
    args = parser.parse_args()
    rows = []
    for name in args.animals:
        for case in calibration.CASES:
            row = run(config.get(name), case)
            rows.append(row)
            ratio = f"{row['ratio']:.2f}" if row["ratio"] is not None else "-"
            print(
                f"{'ok  ' if row['ok'] else 'FAIL'} {name:8s} {row['case']:9s} "
                f"load {row['load']:10.4g}  read {row['reading']:10.4g}  ratio {ratio:>5s}  "
                f"injured {row['cause'] or '-'}",
                flush=True,
            )
    out = HERE / "out"
    out.mkdir(exist_ok=True)
    (out / "calibration.json").write_text(json.dumps(rows, indent=1) + "\n")


if __name__ == "__main__":
    main()
