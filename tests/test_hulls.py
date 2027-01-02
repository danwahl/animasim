"""The trunk hulls: in step with the glb, within the vertex limit, covering the skin, and the
rat's as DojoRat's."""

import numpy as np
import pytest
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

from animasim import config, hulls

RAT = config.get("rat")


def assert_same_hull(stored, built):
    """The same hull, but for a near-tie in ``hulls.hull``'s vertex choice, which floating
    point can break either way on another machine."""
    assert len(stored) == len(built)
    if len(built) < 4:
        np.testing.assert_allclose(stored, built, atol=1e-5)
        return
    gap = np.linalg.norm(stored[:, None] - built[None], axis=2).min(axis=0)
    assert (gap < 1e-5).mean() >= 0.9  # as sets: an early tie reorders later picks
    assert ConvexHull(stored).volume == pytest.approx(ConvexHull(built).volume, rel=0.02)


@pytest.mark.parametrize("animal", config._ANIMALS, ids=lambda a: a.name)
def test_hulls_match_the_glb(animal):
    stored, built = hulls.load(animal), hulls.build(animal)
    assert stored["clips"].keys() == built["clips"].keys()
    assert len(built["clips"]) == animal.clip_count
    for clip, pair in built["clips"].items():
        for kind, vertices in pair.items():
            assert len(vertices) <= hulls.MAX_VERTICES
            assert_same_hull(stored["clips"][clip][kind], vertices)
    assert stored["bones"].keys() == built["bones"].keys()
    for bone, pieces in built["bones"].items():
        assert len(stored["bones"][bone]) == len(pieces)
        for a, b in zip(stored["bones"][bone], pieces, strict=True):
            assert len(b) <= hulls.MAX_VERTICES
            assert_same_hull(a, b)
    for clip, poses in built["poses"].items():
        for bone, rows in poses.items():
            np.testing.assert_allclose(stored["poses"][clip][bone], rows, atol=1e-5)
    assert stored["loops"] == pytest.approx(built["loops"], abs=1e-4)
    for clip, gait in built["gaits"].items():
        assert stored["gaits"][clip] == pytest.approx(gait, abs=1e-4)


@pytest.mark.parametrize("animal", config._ANIMALS, ids=lambda a: a.name)
def test_gaits_run_faster_than_they_walk(animal):
    gaits = hulls.load(animal)["gaits"]
    walk = gaits.pop("Walk")
    assert walk["low"] <= walk["speed"] <= walk["high"] and walk["speed"] > 0
    for faster in gaits.values():
        assert faster["speed"] > 2 * walk["speed"]


def test_rat_walks_as_in_dojorat():
    # DojoRat's paws each want 0.060 to 0.079 m/s; it walks the clip at 0.067.
    assert 0.055 < hulls.load(RAT)["gaits"]["Walk"]["speed"] < 0.08
    assert hulls.load(RAT)["loops"]["Walk"] == pytest.approx(40 / hulls.FPS, abs=1e-4)


@pytest.mark.parametrize("animal", config._ANIMALS, ids=lambda a: a.name)
def test_bone_hulls_cover_the_trunk(animal):
    # A bone's hull is rigid and the skin bends at joints: 99% of the trunk lies within 3% of
    # its length of some bone hull, through every clip (2% but for the donkey's 2.2% and the
    # spider's 2.7%, whose Attack puffs its abdomen).
    skin, stored = hulls.skin(animal), hulls.load(animal)
    length = np.ptp(skin.pose()[skin.trunk], axis=0).max()
    outside = []
    for clip, poses in stored["poses"].items():
        times = skin.times(clip)
        for k in range(0, len(times), 6):
            points = skin.pose(clip, times[k])[skin.trunk]
            frame = {b: hulls.pose_matrix(rows[k]) for b, rows in poses.items()}
            planes = [
                ConvexHull(v).equations
                for vs in hulls.posed(stored["bones"], frame).values()
                for v in vs
            ]
            outside.append(
                np.min([(points @ e[:, :3].T + e[:, 3]).max(axis=1) for e in planes], axis=0)
            )
    assert np.percentile(np.concatenate(outside), 99) < 0.03 * length


def test_a_skin_takes_every_mesh_and_one_hull_per_piece():
    # The stag's antlers are a second mesh on its skin; its head bone carries three hulls (its
    # head and each antler), where the rat's eyes, inside its head, make none.
    stag = hulls.load(config.get("stag"))
    assert len(stag["bones"]["Head"]) == 3
    assert len(hulls.load(RAT)["bones"]["Head"]) == 1


def test_clip_frames_end_on_the_last_key():
    skin = hulls.skin(RAT)
    for clip in skin.clips:
        times = skin.times(clip)
        assert times[0] == 0.0 and times[-1] == skin.duration(clip)
        assert np.diff(times).min() > 0.5 / hulls.FPS


def test_limited_hull_keeps_the_shape():
    skin = hulls.skin(RAT)
    points = np.vstack([f[skin.trunk] for f in skin.frames("Walk")])
    vertices = hulls.hull(points)
    assert hulls.shortfall(points, vertices) < 0.003  # m, on a 21 cm trunk
    assert ConvexHull(vertices).volume > 0.96 * ConvexHull(points).volume


def test_rat_stands_as_in_dojorat():
    # DojoRat's live body: the trunk over Walk and Idle, dropped to the ground, 21 cm from nose
    # to rump, 11.5 cm tall and 8.2 cm across the haunches, without the tail or lower legs.
    h = hulls.load(RAT)["clips"]
    live = hulls.standing(np.vstack([h["Walk"]["clip"], h["Idle"]["clip"]]))
    lo, hi = live.min(0), live.max(0)
    assert hi[2] == pytest.approx(0.115, abs=0.002) and lo[2] == pytest.approx(0.0, abs=0.002)
    assert hi[0] - lo[0] == pytest.approx(0.082, abs=0.002)
    assert lo[1] == pytest.approx(-0.105, abs=0.002)  # nose, facing -Y
    assert 0.10 < hi[1] < 0.13  # rump: the tail's base, not the tail
    assert ConvexHull(live).volume == pytest.approx(1.16e-3, rel=0.06)  # m³, DojoRat's


def test_poses_turn_smoothly_through_half_turns():
    # Quaternions keep to the side of the one before, so frames interpolate; a half turn
    # (w = 0) comes back whole.
    for clip in hulls.load(RAT)["poses"].values():
        for rows in clip.values():
            q = rows[:, 3:]
            assert np.all(np.einsum("ij,ij->i", q[1:], q[:-1]) > 0)
    half = Rotation.from_rotvec(np.pi * np.array([1.0, -1.0, 0.0]) / np.sqrt(2)).as_matrix()
    turns = np.stack([np.eye(3), half])
    for m, q in zip(turns, hulls._quats(turns), strict=True):
        assert np.allclose(hulls.pose_matrix(np.r_[0, 0, 0, q])[:3, :3], m)


def test_standing_hull_fits_the_vertex_limit():
    for animal in config._ANIMALS:
        assert len(hulls.standing(hulls.load(animal)["clips"]["Idle"]["end"])) <= hulls.MAX_VERTICES


def test_lying_hull_rests_on_the_ground():
    end = hulls.load(RAT)["clips"]["Death"]["end"]
    assert end[:, 2].min() < -0.01  # its paws sink below the root
    lying = hulls.lying(end)
    assert lying[:, 2].min() == 0.0 and len(lying) <= hulls.MAX_VERTICES
