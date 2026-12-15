import sys
from pathlib import Path

import pytest

from animasim import calibration, config

pytest.importorskip("mujoco")
sys.path.insert(0, str(Path(__file__).parents[1] / "platforms" / "mujoco"))
import calibrate  # noqa: E402


@pytest.mark.parametrize("case", calibration.CASES, ids=lambda c: c.name)
@pytest.mark.parametrize("animal", config._ANIMALS, ids=lambda a: a.name)
def test_mujoco_scores_each_case(animal, case):
    row = calibrate.run(animal, case)
    assert row["ok"], row
    if case.kind in ("press", "pin"):
        assert row["ratio"] == pytest.approx(1, abs=0.1)
    if case.kind == "stand":
        assert row["reading"] == pytest.approx(0, abs=1e-6)
    if case.kind == "drop":
        assert row["ratio"] == pytest.approx(1, abs=0.35)


def test_state_moves_with_the_centre_of_mass():
    # A body hinged at its origin, its mass 1 m out: the state's velocity at a point matches
    # the point's motion over a step.
    import mujoco
    import numpy as np

    model = mujoco.MjModel.from_xml_string(
        '<mujoco><option gravity="0 0 0"/><worldbody><body name="bar"><joint type="hinge"'
        ' axis="0 0 1"/><geom type="sphere" size="0.1" pos="1 0 0"/></body></worldbody></mujoco>'
    )
    data = mujoco.MjData(model)
    data.qvel[0] = 10.0
    calibrate.refresh(model, data)
    point, body = np.array([0.3, 0.0, 0.0]), model.body("bar").id
    expected = calibrate.state(model, data, body).velocity_at(point)
    assert np.allclose(expected, [0.0, 3.0, 0.0])
