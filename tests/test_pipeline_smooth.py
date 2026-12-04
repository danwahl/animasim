import numpy as np

from animasim import pipeline


def _normals(path):
    lines = path.read_text().splitlines()
    vn = np.array([[float(x) for x in ln.split()[1:]] for ln in lines if ln.startswith("vn ")])
    corners = [int(c.split("/")[2]) - 1 for ln in lines if ln.startswith("f ")
               for c in ln.split()[1:]]
    return vn, corners


def test_smooth_obj_keeps_a_cubes_faces_flat(tmp_path):
    v = [f"v {x} {y} {z}" for x in (0, 1) for y in (0, 1) for z in (0, 1)]
    quads = ["1 2 4 3", "5 7 8 6", "1 5 6 2", "3 4 8 7", "1 3 7 5", "2 6 8 4"]
    src = tmp_path / "cube.obj"
    src.write_text("\n".join(v + [f"f {q}" for q in quads]) + "\n")
    pipeline._smooth_obj(src, tmp_path / "out" / "cube.obj")
    vn, corners = _normals(tmp_path / "out" / "cube.obj")
    assert len(vn) == 6 and len(corners) == 24  # 90-degree edges stay creased


def test_smooth_obj_shares_a_normal_across_a_shallow_fold(tmp_path):
    a = np.radians(15)  # two triangles folded 30 degrees along x = 0
    src = tmp_path / "fold.obj"
    c, s = np.cos(a), np.sin(a)
    src.write_text(f"v 0 0 0\nv 0 1 0\nv {c} 0.5 {s}\nv {-c} 0.5 {s}\nf 1 3 2\nf 1 2 4\n")
    pipeline._smooth_obj(src, tmp_path / "fold_smooth.obj")
    vn, corners = _normals(tmp_path / "fold_smooth.obj")
    shared = [corners[0], corners[2]], [corners[3], corners[4]]  # vertices 1 and 2 in each face
    assert all(np.allclose(vn[i], vn[j]) for i, j in shared)
    assert np.allclose(vn[corners[0]], [0, 0, 1], atol=1e-6)
