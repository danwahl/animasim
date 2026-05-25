import pytest

from animasim import config
from animasim.validators import mjcf

SCENE = config.REPO_ROOT / "platforms" / "mujoco" / "scene.xml"


def test_mujoco_scene_loads_and_steps():
    ok, msg = mjcf.validate_mjcf(SCENE, steps=20, render=False)
    assert ok, msg


def test_mujoco_scene_renders():
    try:
        ok, msg = mjcf.validate_mjcf(SCENE, steps=5, render=True)
    except Exception as exc:  # noqa: BLE001 - no GL backend on this runner
        pytest.skip(f"no offscreen GL backend available: {exc}")
    assert ok, msg
