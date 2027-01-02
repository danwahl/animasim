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
    heights = []
    for _ in range(1000):
        mujoco.mj_step(model, data)
        heights.append(data.qpos[2])
    assert model.body_mass[1] == pytest.approx(config.get(animal).mass_kg)
    assert abs(np.mean(heights[-250:])) < 1e-3
    assert np.ptp(heights[-250:]) < 1.5e-3  # the chicken's contacts chatter by 0.7 mm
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


def test_mujoco_skin_follows_the_glb():
    mujoco = pytest.importorskip("mujoco")
    pytest.importorskip("pygltflib")
    from animasim import config, hulls, pipeline
    from animasim.mujoco import Animation

    s = hulls.skin(config.get("rat"))
    model = mujoco.MjModel.from_xml_path(str(get_mjcf("rat", skinned=True)))
    data = mujoco.MjData(model)
    rat = Animation(model, "rat")
    scene = mujoco.MjvScene(model, maxgeom=100)
    cats = mujoco.mjtCatBit.mjCAT_ALL
    used = [u for _, u, _ in pipeline.skin_parts(s)]
    for t in (0.0, 0.37, s.duration("Walk")):
        rat.apply(data, "Walk", t, loop=False)
        mujoco.mj_forward(model, data)
        args = (mujoco.MjvOption(), mujoco.MjvPerturb(), mujoco.MjvCamera(), cats, scene)
        mujoco.mjv_updateScene(model, data, *args)
        truth = s.pose("Walk", t)
        for i, u in enumerate(used):
            a, n = scene.skinvertadr[i], scene.skinvertnum[i]
            got = np.asarray(scene.skinvert[3 * a : 3 * (a + n)]).reshape(-1, 3)
            np.testing.assert_allclose(got, truth[u], atol=1e-4)  # float32 clips


def test_sapien_skin_matches_mujoco():
    mujoco = pytest.importorskip("mujoco")
    from animasim import sapien
    from animasim.clips import Clips
    from animasim.mujoco import Animation

    model = mujoco.MjModel.from_xml_path(str(get_mjcf("rat", skinned=True)))
    data = mujoco.MjData(model)
    rat, clips = Animation(model, "rat"), Clips("rat")
    skins = sapien._skins(get_mjcf("rat", skinned=True), clips.bodies)
    scene = mujoco.MjvScene(model, maxgeom=100)
    args = (mujoco.MjvOption(), mujoco.MjvPerturb(), mujoco.MjvCamera())
    for clip, t in (("Walk", 0.37), ("Idle", 1.1), ("Death", 9.0)):
        rat.apply(data, clip, t, loop=clip != "Death")
        mujoco.mj_forward(model, data)
        mujoco.mjv_updateScene(model, data, *args, mujoco.mjtCatBit.mjCAT_ALL, scene)
        bones = clips.pose(clip, t, loop=clip != "Death")
        for i, skin in enumerate(skins):
            a, n = scene.skinvertadr[i], scene.skinvertnum[i]
            got = np.asarray(scene.skinvert[3 * a : 3 * (a + n)]).reshape(-1, 3)
            np.testing.assert_allclose(sapien._skin(skin, bones)[0], got, atol=1e-6)


def test_the_chickens_own_uvs_reach_its_models():
    """Its feathers and scales keep the source's UV at each vertex, in the static and the animated
    MJCF."""
    pytest.importorskip("pygltflib")
    import xml.etree.ElementTree as ET

    from scipy.spatial import cKDTree

    from animasim import config, hulls, pipeline

    s = hulls.skin(config.get("chicken"))
    static, skinned = (ET.parse(get_mjcf("chicken", skinned=k)).getroot() for k in (False, True))
    textured = {m.get("name") for m in static.iter("material") if m.get("texture")}
    assert textured == {"chicken_Feathers", "chicken_Skin"}
    meshes = {m.get("name"): m.get("file") for m in static.iter("mesh")}
    parts = {f"chicken_{m}": used for m, used, _ in pipeline.skin_parts(s, own_uvs=True)}
    for name in textured:
        skin = next(k for k in skinned.iter("skin") if k.get("name") == name)
        got = np.array(skin.get("texcoord").split(), float).reshape(-1, 2)
        np.testing.assert_allclose(got, s.uv[parts[name]], atol=1e-5)
        geom = next(g for g in static.iter("geom") if g.get("material") == name)
        lines = (get_mjcf("chicken").parent / meshes[geom.get("mesh")]).read_text().splitlines()
        v, vt = (np.array([ln.split()[1:n] for ln in lines if ln.startswith(k)], float)
                 for k, n in (("v ", 4), ("vt ", 3)))
        corners = np.array([c.split("/")[:2] for ln in lines if ln.startswith("f ")
                            for c in ln.split()[1:]], int) - 1
        used = np.unique(s.faces[s.materials == name.removeprefix("chicken_")])
        source = cKDTree(np.c_[s.positions[used], s.uv[used]])
        assert source.query(np.c_[v[corners[:, 0]], vt[corners[:, 1]]])[0].max() < 1e-4


@pytest.mark.parametrize("animal", ["husky", "chicken"])  # a dotted material name, own UVs
def test_regenerating_a_skin_keeps_its_texture(animal, tmp_path, monkeypatch):
    pytest.importorskip("pygltflib")
    import shutil
    import xml.etree.ElementTree as ET

    from animasim import config, pipeline

    committed = get_mjcf(animal, skinned=True)
    static = shutil.copy(get_mjcf(animal), tmp_path)
    monkeypatch.setattr(config, "generated_mjcf", lambda _: type(committed)(static))
    pipeline._add_skin(config.get(animal))

    def textured(path):
        return {k.get("name") for k in ET.parse(path).iter("skin") if k.get("texcoord")}

    assert textured(tmp_path / committed.name) == textured(committed) != set()


def test_the_chickens_neck_bends_smoothly():
    """Every joint of it bends, and none snaps from one frame to the next."""
    pytest.importorskip("pygltflib")
    from animasim import config, hulls

    neck = ("Body", "Neck1", "Neck2", "Neck3", "Head")
    clips = hulls.clip_poses(hulls.skin(config.get("chicken")), neck)
    for clip, poses in clips.items():
        turns = [np.array([hulls.pose_matrix(row)[:3, :3] for row in poses[b]]) for b in neck]
        for below, bone, name in zip(turns, turns[1:], neck[1:], strict=False):
            local = below.transpose(0, 2, 1) @ bone

            def angle(a, b):
                trace = np.einsum("nij,nij->n", a, b)
                return np.degrees(np.arccos(np.clip((trace - 1) / 2, -1, 1)))

            assert angle(local[1:], local[:-1]).max() < 30, f"{name} snaps in {clip}"
            if clip == "Preen":
                assert angle(local, np.broadcast_to(local[0], local.shape)).max() > 20, name
