"""The static MJCF and URDF models: each loads, weighs the animal's mass, and its collider
stands it on the ground."""

import numpy as np
import pytest

from animasim import config, get_mjcf, get_urdf, list_animals


@pytest.mark.parametrize("animal", list_animals())
def test_mjcf_stands_on_the_ground(animal):
    mujoco = pytest.importorskip("mujoco")
    spec = mujoco.MjSpec.from_file(str(get_mjcf(animal)))
    spec.worldbody.add_geom(type=mujoco.mjtGeom.mjGEOM_PLANE, size=[5, 5, 0.1])
    body = spec.body(animal)
    body.add_freejoint()
    body.pos = [0, 0, 0.05]
    model = spec.compile()
    data = mujoco.MjData(model)
    for _ in range(1000):
        mujoco.mj_step(model, data)
    assert model.body_mass[1] == pytest.approx(config.get(animal).mass_kg)
    assert abs(data.qpos[2]) < 1e-3
    assert np.abs(data.qpos[4:6]).max() < 0.02  # upright


@pytest.mark.parametrize("animal", list_animals())
def test_urdf_stands_on_the_ground(animal):
    sapien = pytest.importorskip("sapien")
    from pathlib import Path

    from sapien import physx

    scene = sapien.Scene([physx.PhysxCpuSystem()])  # physics alone: no GPU
    scene.set_timestep(1 / 240)
    scene.add_ground(0, render=False)
    loader = scene.create_urdf_loader()
    loader.fix_root_link = False
    _, (builder,), _ = loader.parse(str(get_urdf(animal)))
    assert builder.visual_records and all(
        Path(r.filename).is_file() for r in builder.visual_records
    )
    builder.visual_records = []  # rendering needs a GPU
    builder.initial_pose = sapien.Pose([0, 0, 0.05])
    entity = builder.build()
    body = entity.find_component_by_type(physx.PhysxRigidDynamicComponent)
    for _ in range(480):
        scene.step()
    assert body.mass == pytest.approx(config.get(animal).mass_kg)
    assert abs(entity.pose.p[2]) < 1e-3
    assert np.abs(entity.pose.q[1:3]).max() < 0.01  # upright


def test_sapien_fur_tints_each_furred_material():
    sapien = pytest.importorskip("sapien")
    from animasim.sapien import fur

    try:
        scene = sapien.Scene()
    except RuntimeError as exc:  # no GPU renderer on this runner
        pytest.skip(f"no SAPIEN renderer: {exc}")
    _, (builder,), _ = scene.create_urdf_loader().parse(str(get_urdf("rat")))
    rat = builder.build()
    fur(rat, "rat", size=64)
    body = rat.find_component_by_type(sapien.render.RenderBodyComponent)
    textured = [s for s in body.render_shapes if s.parts[0].material.base_color_texture]
    assert len(textured) == 1  # the rat's grey coat
