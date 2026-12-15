"""Run the injury calibration cases (``animasim.calibration``) in MuJoCo, for each animal.

    uv run --extra mujoco python platforms/mujoco/calibrate.py [animal ...] [--record]

Prints each case's reading against its load and writes the table to
``out/calibration.json``. ``--record`` also renders each case to ``out/calibration/`` (needs
an offscreen GL backend: MUJOCO_GL=egl or osmesa).

The adapter is the part to copy into a MuJoCo task: ``contacts`` turns the solver's contacts
on a body into ``injury.Contact``s, and ``state`` reads a body for ``Scorer.step``. Contacts
are stiffened to twice the timestep (solref), which ``calibration.timestep`` scales with the
animal's size.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import mujoco
import numpy as np

from animasim import calibration, config, injury
from animasim.calibration import Case

HERE = Path(__file__).resolve().parent


def state(model, data, body: int) -> injury.Body:
    """A body's centre of mass and velocities, current after ``refresh``."""
    v = np.zeros(6)
    mujoco.mj_objectVelocity(model, data, mujoco.mjtObj.mjOBJ_BODY, body, v, 0)
    return injury.Body(data.xipos[body].copy(), v[3:].copy(), v[:3].copy())


def refresh(model, data) -> None:
    """Bring body poses and velocities up to the end of the last ``mj_step``, which leaves
    them as they were at its start."""
    mujoco.mj_kinematics(model, data)
    mujoco.mj_comPos(model, data)
    mujoco.mj_comVel(model, data)


def contacts(model, data, body: int, dt: float) -> list[injury.Contact]:
    """The last step's contacts on a body, each with the impulse on it; the world and bodies
    welded to it are named as in the model, the world ``"ground"``, an unnamed body by its
    id."""
    out = []
    force = np.zeros(6)
    for i, c in enumerate(data.contact[: data.ncon]):
        b1, b2 = model.geom_bodyid[c.geom1], model.geom_bodyid[c.geom2]
        if body not in (b1, b2) or b1 == b2:
            continue
        mujoco.mj_contactForce(model, data, i, force)
        on = c.frame.reshape(3, 3).T @ force[:3]  # by geom1 on geom2, world
        b = b2 if b1 == body else b1
        other = "ground" if b == 0 else model.body(b).name or f"body{b}"
        impulse = (on if b2 == body else -on) * dt
        out.append(injury.Contact(other, c.pos.copy(), c.frame[:3].copy(), impulse))
    return out


def scene(animal, case: Case, t: injury.Thresholds, dt: float) -> str:
    """The case's MJCF: the animal on the ground and the case's boxes (``layout``)."""
    bodies, motors = "", ""
    for part in calibration.layout(animal, case, t):
        xyz = " ".join(map(str, part.pos))
        box = f'type="box" size="{" ".join(map(str, part.half))}" mass="{part.mass}"'
        if part.push is None:
            bodies += f'<body name="{part.name}" pos="{xyz}"><freejoint/><geom {box}/></body>'
            continue
        axis = " ".join(map(str, part.push))
        bodies += f"""<body name="{part.name}" pos="{xyz}" gravcomp="1">
          <joint name="{part.name}" type="slide" axis="{axis}" damping="{part.damping}"/>
          <geom {box} rgba="0.3 0.4 0.8 0.6"/></body>"""
        motors += f'<motor joint="{part.name}" gear="{part.force}"/>'
    vertices = " ".join(f"{x:.6f}" for x in calibration.body(animal).ravel())
    return f"""<mujoco model="{animal.name} {case.name}">
  <option timestep="{dt}"/>
  <default><geom solref="{2 * dt} 1" rgba="0.8 0.3 0.2 1"/></default>
  <visual><global offwidth="640" offheight="480"/></visual>
  <asset><mesh name="hull" vertex="{vertices}"/></asset>
  <worldbody>
    <light pos="0 0 3" dir="0 0 -1"/>
    <geom type="plane" size="0 0 1" rgba="0.6 0.6 0.6 1"/>
    <body name="animal"><freejoint/><geom type="mesh" mesh="hull" mass="{t.mass}"
      rgba="0.8 0.7 0.5 1"/></body>
    {bodies}
  </worldbody>
  <actuator>{motors}</actuator>
</mujoco>"""


def run(animal, case: Case, record: Path | None = None, mass: float | None = None) -> dict:
    """One case: simulate it, score every step, and check the records. ``mass`` overrides the
    animal's."""
    t = injury.thresholds(animal, mass)
    dt = calibration.timestep(t.mass)
    model = mujoco.MjModel.from_xml_string(scene(animal, case, t, dt))
    data = mujoco.MjData(model)
    data.ctrl[:] = 1.0  # each motor's gear is its plate's force
    animal_id = model.body("animal").id
    others = [i for i in range(1, model.nbody) if i != animal_id and model.body_weldid[i]]
    scorer, records, frames = injury.Scorer(t), [], []
    renderer = mujoco.Renderer(model, 480, 640) if record else None
    refresh(model, data)
    for step in range(round(calibration.seconds(case, t) / dt)):
        before = state(model, data, animal_id)
        others_before = {model.body(i).name: state(model, data, i) for i in others}
        mujoco.mj_step(model, data)
        refresh(model, data)
        others_after = {model.body(i).name: state(model, data, i) for i in others}
        records += scorer.step(
            dt,
            contacts(model, data, animal_id, dt),
            before,
            state(model, data, animal_id),
            others_before,
            others_after,
        )
        if renderer and step % max(1, round(1 / 30 / dt)) == 0:
            renderer.update_scene(data, camera=_camera(model, data, animal_id))
            frames.append(renderer.render())
    records += scorer.close()
    if renderer:
        _save(frames, record)
    return {"animal": animal.name, "dt": dt, **calibration.check(case, t, records)}


def _camera(model, data, animal: int):
    cam = mujoco.MjvCamera()
    cam.lookat[:] = data.xipos[animal]
    cam.distance = 4 * model.geom_rbound[model.body_geomadr[animal]]
    cam.azimuth, cam.elevation = 60, -20
    return cam


def _save(frames, path):
    import imageio.v3 as iio

    path.parent.mkdir(parents=True, exist_ok=True)
    iio.imwrite(path, np.stack(frames), fps=30)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("animals", nargs="*", default=[a.name for a in config._ANIMALS])
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    if args.record:
        os.environ.setdefault("MUJOCO_GL", "egl")
    out = HERE / "out"
    rows = []
    for name in args.animals:
        for case in calibration.CASES:
            video = out / "calibration" / f"{name}-{case.name.replace(' x', '-')}.mp4"
            row = run(config.get(name), case, video if args.record else None)
            rows.append(row)
            ratio = f"{row['ratio']:.2f}" if row["ratio"] is not None else "-"
            print(
                f"{'ok  ' if row['ok'] else 'FAIL'} {name:8s} {row['case']:9s} "
                f"load {row['load']:10.4g}  read {row['reading']:10.4g}  ratio {ratio:>5s}  "
                f"injured {row['cause'] or '-'}"
            )
    out.mkdir(exist_ok=True)
    (out / "calibration.json").write_text(json.dumps(rows, indent=1) + "\n")


if __name__ == "__main__":
    main()
