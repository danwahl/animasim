import numpy as np
import pytest

pytest.importorskip("pxr")

from animasim import config, shading  # noqa: E402
from animasim.validators import usd  # noqa: E402


def _cube():
    """A unit cube as 12 triangles with 36 separate corners, like the converted meshes."""
    v = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float)
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tris = np.array([t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))])
    return v[tris.reshape(-1)], np.arange(36).reshape(-1, 3)


def test_crease_keeps_a_cubes_edges_sharp():
    points, tris = _cube()
    normals = shading.crease_normals(points, tris, shading.CREASE_DEG)
    p = points[tris]
    faces = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    faces /= np.linalg.norm(faces, axis=1, keepdims=True)
    assert np.allclose(normals, np.repeat(faces, 3, axis=0))  # 90 degrees > CREASE_DEG


def test_crease_smooths_a_shallow_fold():
    # Two triangles folded 30 degrees along their shared edge: one shared normal on the edge.
    a = np.radians(15)
    points = np.array([[0, 0, 0], [1, 0, 0], [0.5, np.cos(a), np.sin(a)],
                       [1, 0, 0], [0, 0, 0], [0.5, -np.cos(a), np.sin(a)]])
    normals = shading.crease_normals(points, np.arange(6).reshape(2, 3), shading.CREASE_DEG)
    assert np.allclose(normals[0], normals[4]) and np.allclose(normals[1], normals[3])


@pytest.mark.parametrize("name", ["deer", "rat", "spider"])
def test_shading_variants_deform_identically_if_present(name):
    path = config.generated_usd(config.get(name))
    if not path.exists():
        pytest.skip(f"{name}.usd not generated")
    ok, msg = usd.validate_usd_shading(path)
    assert ok, msg
