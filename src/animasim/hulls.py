"""Convex hulls of an animal's trunk, posed through each of its animation clips.

A simulator gives the animal a rigid body for contacts and injury scoring
(``animasim.injury``), and that body needs a collider every simulator shares. The hulls
come from the generated glb's trunk: its vertices less the rig's ``limbs`` (lower legs, the
tail past its base, ears), each vertex going with the joint that weighs most on it. There
are two kinds:

- one body per clip: the trunk's hull over the clip posed at ``FPS``, and of its last
  frame (Death's is the injured body), in the animal's frame (Z-up, metres, root on the
  ground);
- one body per trunk bone, as games give a character: each bone's hull in its own frame,
  with the bone's pose through each clip to carry it. Neighbouring bones overlap at the
  joint, so a simulator must not collide an animal's bones with each other.

Each hull is cut to ``MAX_VERTICES`` here, so every simulator collides with the same shape.

``animasim convert`` writes them to ``assets/generated/hulls/<animal>.json``; ``load`` reads
them back with numpy alone.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

FPS = 30
# Vertices per hull: Isaac's default convex limit (PhysX allows 255; MuJoCo has none), so
# every simulator collides with the same shape.
MAX_VERTICES = 64
# A vertex belongs to each bone carrying at least this much of its weight; bones with fewer
# than MIN_BONE_VERTICES get no hull of their own.
BONE_WEIGHT = 0.25
MIN_BONE_VERTICES = 6
FLAT = 0.05  # a bone's vertices thinner than this fraction of their length make no hull
GAITS = ("Walk", "Run", "Gallop")  # clips played in place, whose feet set the body's speed
# A foot is planted while its lowest point is within this fraction of the animal's height of
# its ground: the median height of its lower half of frames (a paw can dip through the floor).
PLANTED = 0.01
_Z_UP = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)  # Y-up to Z-up
# glTF accessor component types.
_DTYPES = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
_WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def clip_name(animation: str) -> str:
    """A clip's name without the armature prefixes Blender adds ("HorseArmature|Horse_Idle")."""
    return animation.split("|")[-1].split("_", 1)[-1] if "|" in animation else animation


def _accessor(gltf, index):
    acc = gltf.accessors[index]
    view = gltf.bufferViews[acc.bufferView]
    blob = gltf.binary_blob()
    dtype, width = np.dtype(_DTYPES[acc.componentType]), _WIDTH[acc.type]
    start = (view.byteOffset or 0) + (acc.byteOffset or 0)
    stride = view.byteStride or dtype.itemsize * width
    rows = np.lib.stride_tricks.as_strided(
        np.frombuffer(
            blob, np.uint8, offset=start, count=stride * (acc.count - 1) + dtype.itemsize * width
        ),
        shape=(acc.count, dtype.itemsize * width),
        strides=(stride, 1),
    )
    out = np.ascontiguousarray(rows).view(dtype).reshape(acc.count, width)
    if acc.normalized:
        out = np.maximum(out / np.iinfo(dtype).max, -1.0)
    return out.astype(np.float64) if dtype.kind == "f" or acc.normalized else out


def _quat_matrix(q):
    x, y, z, w = q
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def _trs(t, r, s):
    m = np.eye(4)
    m[:3, :3] = _quat_matrix(r) * s
    m[:3, 3] = t
    return m


def _sample(times, values, interpolation, t, rotation):
    """A channel's value at time t."""
    if interpolation == "CUBICSPLINE":
        raise NotImplementedError("CUBICSPLINE animation: bake the clip to LINEAR keys")
    k = int(np.clip(np.searchsorted(times, t, side="right") - 1, 0, len(times) - 1))
    if interpolation == "STEP" or k == len(times) - 1 or t <= times[0]:
        return values[k]
    a = (t - times[k]) / (times[k + 1] - times[k])
    v0, v1 = values[k], values[k + 1]
    if not rotation:
        return v0 + a * (v1 - v0)
    if np.dot(v0, v1) < 0:
        v1 = -v1
    q = v0 + a * (v1 - v0)  # nlerp: close enough to slerp between keyframes
    return q / np.linalg.norm(q)


class Skin:
    """A glb's skinned meshes (all bound to one skin, such as the stag's body and antlers),
    posed by its clips. ``trunk`` marks the vertices whose heaviest joint does not match
    ``limbs`` (``config.Rig.limbs``). Bones must scale evenly and not mirror."""

    def __init__(self, path: Path, limbs: str):
        from pygltflib import GLTF2

        g = self.gltf = GLTF2().load(str(path))
        self.parent = {c: i for i, n in enumerate(g.nodes) for c in n.children or []}
        nodes = [n for n in g.nodes if n.mesh is not None and n.skin is not None]
        if len({n.skin for n in nodes}) != 1:
            raise ValueError(f"{path}: expected one skin, found {len({n.skin for n in nodes})}")
        skin = g.skins[nodes[0].skin]
        self.joints = skin.joints
        if skin.inverseBindMatrices is None:
            self.inverse_bind = np.tile(np.eye(4), (len(self.joints), 1, 1))
        else:  # column-major
            ibm = _accessor(g, skin.inverseBindMatrices).reshape(-1, 4, 4)
            self.inverse_bind = ibm.transpose(0, 2, 1)
        positions, uvs, joints, weights, faces, materials, base = [], [], [], [], [], [], 0
        for prim in (p for n in nodes for p in g.meshes[n.mesh].primitives):
            a = prim.attributes
            positions.append(_accessor(g, a.POSITION))
            uvs.append(np.zeros((len(positions[-1]), 2)) if a.TEXCOORD_0 is None
                       else _accessor(g, a.TEXCOORD_0) * (1, -1) + (0, 1))
            faces.append(_accessor(g, prim.indices).reshape(-1, 3) + base)
            materials += [g.materials[prim.material].name] * len(faces[-1])
            base += len(positions[-1])
            sets = [(a.JOINTS_0, a.WEIGHTS_0)]
            if getattr(a, "JOINTS_1", None) is not None:  # pygltflib keeps extras as attributes
                sets.append((a.JOINTS_1, a.WEIGHTS_1))
            joints.append(np.hstack([_accessor(g, j) for j, _ in sets]))
            weights.append(np.hstack([_accessor(g, w) for _, w in sets]))
        width = max(j.shape[1] for j in joints)
        joints = [np.pad(j, ((0, 0), (0, width - j.shape[1]))) for j in joints]
        weights = [np.pad(w, ((0, 0), (0, width - w.shape[1]))) for w in weights]
        self.positions, self.faces = np.vstack(positions), np.vstack(faces)
        self.uv = np.vstack(uvs)  # v up, as in an OBJ; 0 where the glb has none
        self.materials = np.array(materials)  # each face's glTF material
        self.vertex_joints, w = np.vstack(joints), np.vstack(weights)
        self.weights = w / w.sum(axis=1, keepdims=True)
        limb = re.compile(limbs)
        self.limb = np.array([bool(limb.search(g.nodes[j].name or "")) for j in self.joints])
        dominant = self.vertex_joints[np.arange(len(self.weights)), self.weights.argmax(1)]
        self.trunk = ~self.limb[dominant]
        self.piece = _pieces(self.positions, self.faces)
        self.clips = {}
        rest = self._world(None, 0.0)[:, :3, :3]
        for m in (np.linalg.inv(self.inverse_bind)[:, :3, :3], rest):
            stretch = np.linalg.svd(m, compute_uv=False)
            if (np.linalg.det(m) <= 0).any() or (stretch[:, 0] > 1.001 * stretch[:, 2]).any():
                raise ValueError(f"{path}: a bone is mirrored or scaled unevenly")
        self.scale = np.cbrt(np.linalg.det(rest))  # per joint: its own units to metres
        for anim in g.animations:
            channels = []
            for ch in anim.channels:
                if ch.target.node is None:
                    continue
                sampler = anim.samplers[ch.sampler]
                times = _accessor(g, sampler.input)[:, 0]
                values = _accessor(g, sampler.output)
                channels.append(
                    (ch.target.node, ch.target.path, times, values, sampler.interpolation)
                )
            name = clip_name(anim.name)
            if name in self.clips:
                raise ValueError(f"{path}: two clips named {name}")
            self.clips[name] = channels

    def duration(self, clip: str) -> float:
        return max(times[-1] for _, _, times, _, _ in self.clips[clip])

    def _world(self, clip: str | None, t: float) -> np.ndarray:
        """Each joint's world matrix at time t of clip (the rest pose for None), Y-up."""
        g = self.gltf
        local = {}
        for i, n in enumerate(g.nodes):
            local[i] = [
                np.array(n.translation or [0, 0, 0], float),
                np.array(n.rotation or [0, 0, 0, 1], float),
                np.array(n.scale or [1, 1, 1], float),
            ]
        for node, path, times, values, interp in self.clips.get(clip, []):
            if path in ("translation", "rotation", "scale"):
                slot = ("translation", "rotation", "scale").index(path)
                local[node][slot] = _sample(times, values, interp, t, path == "rotation")
        world = {}

        def world_of(i):
            if i not in world:
                n = g.nodes[i]  # only TRS animates: a node given as a matrix holds still
                m = np.array(n.matrix, float).reshape(4, 4).T if n.matrix else _trs(*local[i])
                world[i] = world_of(self.parent[i]) @ m if i in self.parent else m
            return world[i]

        return np.stack([world_of(j) for j in self.joints])

    def pose(self, clip: str | None = None, t: float = 0.0) -> np.ndarray:
        """Every vertex, skinned at time t of clip (the rest pose for None): Z-up metres."""
        mats = self._world(clip, t) @ self.inverse_bind
        p = np.c_[self.positions, np.ones(len(self.positions))]
        skinned = np.einsum("vk,vkij,vj->vi", self.weights, mats[self.vertex_joints], p)[:, :3]
        return skinned @ _Z_UP[:3, :3].T

    def bone_poses(self, clip: str | None = None, t: float = 0.0) -> dict[str, np.ndarray]:
        """Each bone's rigid transform (4x4, Z-up metres) at time t of clip, for its hull."""
        world = self._world(clip, t)
        out = {}
        for k, j in enumerate(self.joints):
            m = _Z_UP @ world[k]
            u, _, vt = np.linalg.svd(m[:3, :3])  # rigid: a clip that scales a bone (the
            m[:3, :3] = u @ vt  # spider's Attack puffs its abdomen) moves its hull unscaled
            out[self.gltf.nodes[j].name] = m
        return out

    def bones(self, least: int = MIN_BONE_VERTICES) -> dict[str, list[np.ndarray]]:
        """Each trunk bone's vertices in its own frame (metres), one array per piece of the
        mesh (the stag's head and each antler): those the bone carries at least
        ``BONE_WEIGHT`` of, so neighbouring bones overlap at the joint. A piece with fewer than
        ``least`` distinct vertices, flatter than ``FLAT``, or half inside a bigger one (an
        eye in its head) is left out; so is a bone left with no piece."""
        from scipy.spatial import ConvexHull

        p = np.c_[self.positions, np.ones(len(self.positions))]
        out = {}
        for k, j in enumerate(self.joints):
            if self.limb[k]:
                continue
            mine = ((self.vertex_joints == k) & (self.weights >= BONE_WEIGHT)).any(axis=1)
            mine &= self.trunk
            local = (p @ self.inverse_bind[k].T)[:, :3] * self.scale[k]
            pieces = []
            for piece in np.unique(self.piece[mine]):
                # Each point once: the mesh splits its vertices at creases.
                v = np.unique(local[mine & (self.piece == piece)].round(7), axis=0)
                if len(v) < least:
                    continue
                extent = np.linalg.svd(v - v.mean(0), compute_uv=False)
                if extent[2] >= FLAT * extent[0]:  # a strip or sheet of skin has no volume
                    pieces.append(v)
            kept = []
            for h in sorted((ConvexHull(v) for v in pieces), key=lambda h: -h.volume):
                v = h.points[h.vertices]
                if not any(_inside(h.points, k).mean() >= 0.5 for k in kept):
                    kept.append(v)
            if kept:
                out[self.gltf.nodes[j].name] = kept
        return out

    def frames(self, clip: str, fps: float = FPS) -> list[np.ndarray]:
        """The clip's skinned vertices at ``times(clip, fps)``."""
        return [self.pose(clip, t) for t in self.times(clip, fps)]

    def times(self, clip: str, fps: float = FPS) -> np.ndarray:
        """Every 1/fps through the clip, ending on its last key. glTF keeps times in float32,
        so a clip of whole frames ends a hair past its last frame: that frame is the end."""
        end = self.duration(clip)
        return np.append(np.arange(0.0, end - 0.5 / fps, 1 / fps), end)


def hull(points: np.ndarray, most: int = MAX_VERTICES) -> np.ndarray:
    """The vertices of the points' convex hull, at most ``most`` of them: from a tetrahedron
    of far-apart vertices, each next the vertex farthest outside the hull so far. The result
    lies inside the full hull, by ``shortfall``."""
    from scipy.spatial import ConvexHull

    points = points[ConvexHull(points).vertices]
    if len(points) <= most:
        return points
    axis = np.ptp(points, axis=0).argmax()
    a, b = int(points[:, axis].argmin()), int(points[:, axis].argmax())
    line = (points[b] - points[a]) / np.linalg.norm(points[b] - points[a])
    off = points - points[a]
    c = int(np.linalg.norm(off - np.outer(off @ line, line), axis=1).argmax())
    normal = np.cross(line, points[c] - points[a])
    d = int(np.abs(off @ normal).argmax())
    chosen = [a, b, c, d]
    while len(chosen) < most:
        planes = ConvexHull(points[chosen]).equations
        outside = (points @ planes[:, :3].T + planes[:, 3]).max(axis=1)
        far = int(outside.argmax())
        if outside[far] <= 1e-9:
            break
        chosen.append(far)
    kept = points[chosen]
    return kept[ConvexHull(kept).vertices]


def _pieces(positions: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Each vertex's piece of the mesh: vertices joined by faces, once those at the same
    point are welded."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    _, weld = np.unique(positions.round(7), axis=0, return_inverse=True)
    f = weld.ravel()[faces]
    edges = np.r_[f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]
    n = len(positions)
    graph = coo_matrix((np.ones(len(edges)), (edges[:, 0], edges[:, 1])), shape=(n, n))
    return connected_components(graph, directed=False)[1][weld.ravel()]


def _inside(points: np.ndarray, vertices: np.ndarray) -> np.ndarray:
    """Which points lie inside the hull of vertices."""
    from scipy.spatial import ConvexHull

    planes = ConvexHull(vertices).equations
    return (points @ planes[:, :3].T + planes[:, 3]).max(axis=1) <= 0


def shortfall(points: np.ndarray, vertices: np.ndarray) -> float:
    """How far the farthest of the points lies outside the hull of vertices (m)."""
    from scipy.spatial import ConvexHull

    planes = ConvexHull(vertices).equations
    return max(0.0, float((points @ planes[:, :3].T + planes[:, 3]).max(axis=1).max()))


def skin(animal) -> Skin:
    """The animal's generated glb (a ``config.Animal`` or its name), as a Skin with its rig's
    trunk."""
    from . import config

    animal = config.get(animal) if isinstance(animal, str) else animal
    return Skin(config.generated_glb(animal), animal.rig.limbs)


def bone_hulls(skin: Skin) -> dict[str, list[np.ndarray]]:
    """Each trunk bone's hulls, one per piece, in its own frame (metres); pose with
    ``Skin.bone_poses``."""
    return {name: [hull(v) for v in pieces] for name, pieces in skin.bones().items()}


def posed(hulls: dict[str, list[np.ndarray]], poses: dict[str, np.ndarray]) -> dict[str, list]:
    """Bone hulls carried into the animal's frame by bone poses."""
    return {n: [v @ poses[n][:3, :3].T + poses[n][:3, 3] for v in vs] for n, vs in hulls.items()}


def clip_hulls(skin: Skin, fps: float = FPS) -> dict[str, dict[str, np.ndarray]]:
    """Per clip, the trunk's hull over all its frames ("clip") and in its last ("end")."""
    out = {}
    for clip in skin.clips:
        frames = [f[skin.trunk] for f in skin.frames(clip, fps)]
        out[clip] = {"clip": hull(np.vstack(frames)), "end": hull(frames[-1])}
    return out


def _quats(ms: np.ndarray) -> np.ndarray:
    """Rotation matrices' unit quaternions (w, x, y, z), each on the side of the one before,
    so the sequence interpolates; the first has w >= 0."""
    from scipy.spatial.transform import Rotation

    q = np.roll(Rotation.from_matrix(ms).as_quat(), 1, axis=1)
    q[0] *= 1 if q[0, 0] >= 0 else -1
    for k in range(1, len(q)):
        if q[k] @ q[k - 1] < 0:
            q[k] = -q[k]
    return q


def pose_matrix(row: np.ndarray) -> np.ndarray:
    """A stored bone pose (x, y, z, qw, qx, qy, qz) as a 4x4 transform."""
    w, x, y, z = row[3:]
    return _trs(row[:3], (x, y, z, w), 1.0)


def clip_poses(skin: Skin, bones, fps: float = FPS) -> dict[str, dict[str, np.ndarray]]:
    """Per clip, each bone's pose at ``Skin.times``: rows of (x, y, z, qw, qx, qy, qz)."""
    out = {}
    for clip in skin.clips:
        frames = [skin.bone_poses(clip, t) for t in skin.times(clip, fps)]
        out[clip] = {
            b: np.c_[[f[b][:3, 3] for f in frames], _quats([f[b][:3, :3] for f in frames])]
            for b in bones
        }
    return out


def loop(skin: Skin, clip: str, fps: float = FPS) -> float:
    """The clip's period as a loop (s): the clips end on copies of their first frame, which a
    loop must skip or it pauses."""
    times = skin.times(clip, fps)
    first, n = skin.pose(clip, 0.0), len(times)
    while n > 1 and np.abs(skin.pose(clip, times[n - 1]) - first).max() < 1e-6:
        n -= 1
    return float(times[n]) if n < len(times) else float(times[-1] + 1 / fps)


def gait(skin: Skin, clip: str, fps: float = FPS) -> dict[str, float]:
    """The body speed (m/s) at which the in-place clip, played at its own rate, keeps its
    planted feet still: the median of their backward speeds, each foot's lowest three
    vertices frame to frame, with the quartiles (``low``, ``high``) as its spread. Feet are
    the joints whose vertices reach within 2% of the animal's height of the ground at rest,
    less the tail."""
    times = skin.times(clip, fps)
    times = times[times < loop(skin, clip, fps) - 0.5 / fps]
    frames = np.array([skin.pose(clip, t) for t in times])
    rest = skin.pose()
    height = np.ptp(rest[:, 2])
    names = [skin.gltf.nodes[j].name or "" for j in skin.joints]
    dominant = skin.vertex_joints[np.arange(len(skin.weights)), skin.weights.argmax(1)]
    speeds = []
    for k, name in enumerate(names):
        mine = np.flatnonzero(dominant == k)
        if len(mine) < 4 or rest[mine, 2].min() > 0.02 * height or "Tail" in name:
            continue
        z = frames[:, mine, 2].min(axis=1)
        ground = np.median(np.sort(z)[: max(2, len(z) // 2)])
        planted = np.abs(z - ground) < PLANTED * height
        for i in np.flatnonzero(planted[:-1] & planted[1:]):
            contact = mine[np.argsort(frames[i, mine, 2])[:3]]
            dy = frames[i + 1, contact, 1] - frames[i, contact, 1]  # +Y is backward
            speeds.append(dy.mean() / (times[i + 1] - times[i]))
    low, speed, high = np.percentile(speeds, [25, 50, 75])
    return {"speed": float(speed), "low": float(low), "high": float(high)}


def build(animal) -> dict:
    """The animal's hulls and clip timing, from its generated glb: see ``load``."""
    s = skin(animal)
    bones = bone_hulls(s)
    return {
        "clips": clip_hulls(s),
        "bones": bones,
        "poses": clip_poses(s, bones),
        "loops": {c: loop(s, c) for c in s.clips},
        "gaits": {c: gait(s, c) for c in s.clips if c in GAITS},
    }


def write(animal) -> Path:
    """Write the animal's hulls, from its generated glb, to ``config.generated_hulls``."""
    from . import config

    built = build(animal)
    dst = config.generated_hulls(animal)
    dst.parent.mkdir(parents=True, exist_ok=True)

    doc = {
        "animal": animal.name,
        "frame": "the animal's root: Z-up, metres, facing -Y; bone hulls in their bone's frame",
        "fps": FPS,
        "max_vertices": MAX_VERTICES,
        "pose": "x y z qw qx qy qz, per frame from 0 s every 1/fps, ending on the clip's last;"
        " each quaternion on the side of the one before",
        **_listed(built),
    }
    dst.write_text(json.dumps(doc, separators=(",", ":")) + "\n")
    return dst


def _listed(x):
    """Nested arrays as lists, to 0.01 mm."""
    if isinstance(x, dict):
        return {k: _listed(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_listed(v) for v in x]
    return round(x, 4) if isinstance(x, float) else np.round(x, 5).tolist()


def load(animal) -> dict:
    """The animal's hulls (a ``config.Animal`` or its name), read with numpy alone:

    - ``["clips"][clip]["clip"]``: the trunk's hull over the clip, for one rigid body that
      plays it; ``["clips"][clip]["end"]``: the hull of its last frame (Death's: injured);
    - ``["bones"][bone]``: the bone's hulls, one per piece of the mesh, in its own frame;
    - ``["poses"][clip][bone]``: the bone's pose per frame (``pose_matrix``), to carry it;
    - ``["loops"][clip]``: the clip's period as a loop (s), short of its trailing copies of
      its first frame;
    - ``["gaits"][clip]``: for Walk, Run and Gallop, the body speed that keeps the planted
      feet still (m/s), with its spread across feet and frames (``low``, ``high``).
    """
    from . import config

    animal = config.get(animal) if isinstance(animal, str) else animal
    doc = json.loads(config.generated_hulls(animal).read_text())

    def arrays(x):
        return {k: arrays(v) for k, v in x.items()} if isinstance(x, dict) else np.array(x)

    clips, poses = arrays(doc["clips"]), arrays(doc["poses"])
    bones = {b: [np.array(v) for v in vs] for b, vs in doc["bones"].items()}
    return {
        "clips": clips,
        "bones": bones,
        "poses": poses,
        "loops": doc["loops"],
        "gaits": doc["gaits"],
    }


def standing(points: np.ndarray) -> np.ndarray:
    """Points and their drop to the ground plane: a hull over them stands on the ground the
    legs would, as a body whose legs have no collider: their hull, ``MAX_VERTICES`` at most."""
    return hull(np.vstack([points, points * [1.0, 1.0, 0.0]]))


def lying(points: np.ndarray) -> np.ndarray:
    """Points raised to the ground plane where they dip below it: a hull over them lies on the
    ground where the skin does (Death's end pose sinks its paws below the root), ``MAX_VERTICES``
    at most."""
    return hull(np.c_[points[:, :2], np.maximum(points[:, 2], 0.0)])


def rest(animal) -> np.ndarray:
    """The trunk's hull in the rest pose, standing (``standing``): the collider of the static
    MJCF and URDF models, whose meshes are the rest pose."""
    s = skin(animal)
    return standing(s.pose()[s.trunk])


def mass_properties(vertices: np.ndarray, mass: float) -> tuple[np.ndarray, np.ndarray]:
    """A uniform convex hull's centre of mass and its inertia tensor about it (kg m^2)."""
    from scipy.spatial import ConvexHull

    h = ConvexHull(vertices)
    centre = vertices[h.vertices].mean(axis=0)
    canonical = (np.ones((3, 3)) + np.eye(3)) / 120  # second moments of the unit tetrahedron
    volume, first, second = 0.0, np.zeros(3), np.zeros((3, 3))
    for face in h.simplices:  # a tetrahedron from an inner point to each face
        a = (vertices[face] - centre).T
        det = abs(np.linalg.det(a))
        volume += det / 6
        first += det / 24 * a.sum(axis=1)
        second += det * a @ canonical @ a.T
    com = first / volume
    second = second * mass / volume - mass * np.outer(com, com)
    return centre + com, np.trace(second) * np.eye(3) - second
