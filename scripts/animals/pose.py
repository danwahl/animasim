"""Pose an armature by rotations in its own axes and by where its feet and head go, and write
the result as actions. Imported by build_chicken.py inside Blender.

Animals face -Y with Z up. Angles are in degrees: ``pitch`` lifts what is in front of a joint,
``yaw`` turns it to the animal's left, ``roll`` leans the animal to its left.
"""

import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

FPS = 30


def new_scene():
    """An empty scene at FPS: the glTF importer and exporter sample clips at the scene's rate."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = FPS


def turn(pitch=0.0, yaw=0.0, roll=0.0):
    """A rotation in the armature's axes: roll first, then pitch, then yaw."""
    r = math.radians
    return (Matrix.Rotation(r(yaw), 4, "Z") @ Matrix.Rotation(r(-pitch), 4, "X")
            @ Matrix.Rotation(r(roll), 4, "Y"))


class Pose:
    """One frame of an armature, built up from ``base`` (each bone's armature-space matrix).
    A bone follows its parent rigidly, as posed in ``base``, until it is moved; moving a
    bone carries those below it along, as they are posed."""

    def __init__(self, rig):
        self.rig = rig
        self.m = {}

    def matrix(self, bone):
        if bone not in self.m:
            self.m[bone] = self.carried(bone)
        return self.m[bone]

    def carried(self, bone):
        parent = self.rig.parent[bone]
        base = self.rig.base
        if parent is None:
            return base[bone].copy()
        return self.matrix(parent) @ base[parent].inverted() @ base[bone]

    def head(self, bone):
        return self.matrix(bone).translation.copy()

    def _set(self, bone, matrix):
        by = matrix @ self.matrix(bone).inverted()
        for b in self.rig.below[bone]:
            if b in self.m:
                self.m[b] = by @ self.m[b]
        self.m[bone] = matrix

    def move(self, bone, by=(0, 0, 0), about=None, **angles):
        """Rotate a bone about its head (or a point), and shift it, on top of its present
        pose."""
        m = self.matrix(bone)
        at = Matrix.Translation(m.translation if about is None else Vector(about))
        self._set(bone, Matrix.Translation(Vector(by)) @ at @ turn(**angles) @ at.inverted() @ m)

    def place(self, bone, head, **angles):
        """Put a bone's head at a point, in its base orientation turned by the angles."""
        m = turn(**angles) @ self.rig.base[bone]
        m.translation = Vector(head)
        self._set(bone, m)

    def aim(self, bone, tip, target):
        """Turn a bone the shortest way so that ``tip``, a point it carries, points at target."""
        m = self.matrix(bone)
        h = m.translation
        q = (tip - h).rotation_difference(target - h).to_matrix().to_4x4()
        at = Matrix.Translation(h)
        self._set(bone, at @ q @ at.inverted() @ m)

    def two_bone(self, upper, lower, end, target, bend):
        """Bend upper and lower so the point ``end`` at the end of lower lands on target, the
        middle joint going towards the direction ``bend``. ``end`` is in the base pose. Returns
        how far short of the target the limb falls (0 when in reach)."""
        base = self.rig.base
        target, bend = Vector(target), Vector(bend)
        a = (base[lower].translation - base[upper].translation).length
        b = (end - base[lower].translation).length
        hip = self.head(upper)
        reach = target - hip
        d = min(max(reach.length, abs(a - b) * 1.001), (a + b) * 0.9999)
        along = reach.normalized()
        side = (bend - along * bend.dot(along)).normalized()
        x = (a * a - b * b + d * d) / (2 * d)
        knee = hip + along * x + side * math.sqrt(max(a * a - x * x, 0))
        self.aim(upper, self.head(lower), knee)
        tip = self.matrix(lower) @ base[lower].inverted() @ end
        self.aim(lower, tip, target)
        return abs(reach.length - d)

    def arch(self, chain, end, target, **angles):
        """Put bone ``end`` at ``target``, turned as ``place`` does, and lay the chain that
        carries it (root first) along a smooth curve of the chain's own length, longer only
        if it must be to reach. The end's twist is shared out along the chain."""
        base, joints = self.rig.base, [*chain, end]
        rest = [base[b].translation for b in joints]
        body = self.matrix(chain[0]) @ base[chain[0]].inverted()
        head = Matrix.Translation(target) @ turn(**angles) @ Matrix.Translation(-rest[-1])
        # What the curve misses of the rest pose, so that the rest pose comes out as itself.
        off = [r - c for r, c in zip(rest, self._curve(rest, Matrix(), Matrix()), strict=True)]
        at = [c + body.to_3x3() @ o
              for c, o in zip(self._curve(rest, body, head), off, strict=True)]

        def lay(twist):
            for bone, after, here, there in zip(chain, joints[1:], at, at[1:], strict=False):
                self.move(bone, by=here - self.head(bone))
                self.aim(bone, self.head(after), there)
                to = Matrix.Translation(here)
                self._set(bone, to @ Matrix.Rotation(twist, 4, there - here) @ to.inverted()
                          @ self.matrix(bone))

        lay(0)
        q = ((head @ base[end]).to_quaternion() @ self.matrix(end).to_quaternion().inverted())
        axis = (at[-1] - at[-2]).normalized()
        twist = 2 * math.atan2(Vector(q[1:]).dot(axis), q.w)
        twist = (twist + math.pi) % (2 * math.pi) - math.pi
        lay(twist / len(joints))
        self._set(end, head @ base[end])

    @staticmethod
    def _curve(rest, body, head):
        """Points spaced as ``rest`` along a Bezier curve that leaves its first as ``body``
        carries it and comes into its last as ``head`` does, as long as ``rest`` is, or
        shorter where it would have to loop."""
        a, d = np.array(body @ rest[0]), np.array(head @ rest[-1])
        out = np.array((body.to_3x3() @ (rest[1] - rest[0])).normalized())
        into = (head.to_3x3() @ (rest[-1] - rest[-2])).normalized()
        # The joint at the head bends too: it takes up half the turn.
        into = np.array((into + Vector(d - a).normalized()).normalized())
        steps = np.cumsum([0] + [(q - p).length for p, q in zip(rest, rest[1:], strict=False)])
        u = np.linspace(0, 1, 49)[:, None]

        def points(handle):
            b, c = a + out * handle, d - into * handle
            p = (1 - u) ** 3 * a + 3 * u * (1 - u) ** 2 * b + 3 * u * u * (1 - u) * c + u**3 * d
            return p, np.append(0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1)))

        low, high = 0.25 * steps[-1], 0.55 * steps[-1]
        for _ in range(20):
            mid = (low + high) / 2
            low, high = (low, mid) if points(mid)[1][-1] > steps[-1] else (mid, high)
        p, along = points(low)
        s = steps / steps[-1] * along[-1]
        return [Vector([np.interp(x, along, p[:, k]) for k in range(3)]) for x in s]

    def turn_to(self, bone, matrix):
        """Put a bone exactly at ``matrix``, in armature space."""
        self._set(bone, matrix)

    def mix(self, other, share, bones):
        """Turn these bones (parents first) ``share`` of the way to how ``other`` has them,
        each about its own parent."""
        mine = {}
        for bone in bones:
            up = self.rig.parent[bone]
            a, b = (q.matrix(up).inverted() @ q.matrix(bone) for q in (self, other))
            mine[bone] = a.lerp(b, share)
        for bone in bones:
            self._set(bone, self.matrix(self.rig.parent[bone]) @ mine[bone])

    def lowest(self, *bones):
        """The height of the lowest point of the skin that hangs mostly on these bones."""
        rows, points, weights = self.rig.skin[bones] if bones in self.rig.skin else (
            self.rig.gather(bones))
        z = np.zeros(len(points))
        for k, bone in enumerate(rows):
            m = np.array(self.matrix(bone) @ self.rig.rest[bone].inverted())
            z += weights[:, k] * (points @ m[2, :3] + m[2, 3])
        return z.min()


class Rig:
    """An armature, and the pose its clips are authored from."""

    def __init__(self, obj, mesh=None):
        self.obj, self.mesh, self.skin, self.misses = obj, mesh, {}, {}
        self.rest = {b.name: b.matrix_local.copy() for b in obj.data.bones}
        self.parent = {b.name: b.parent.name if b.parent else None for b in obj.data.bones}
        self.below = {b.name: [c.name for c in b.children_recursive] for b in obj.data.bones}
        self.order = [b.name for b in obj.data.bones]  # parents before children
        self.base = dict(self.rest)

    def gather(self, bones):
        """The skin that hangs mostly on these bones, for ``Pose.lowest``."""
        names = [g.name for g in self.mesh.vertex_groups]
        verts = self.mesh.data.vertices
        weights = np.zeros((len(verts), len(names)))
        for v in verts:
            for g in v.groups:
                weights[v.index, g.group] = g.weight
        mine = np.isin(np.array(names)[weights.argmax(1)], bones)
        points = np.array([v.co for v in verts])[mine]
        used = np.flatnonzero(weights[mine].any(0))
        self.skin[bones] = [names[k] for k in used], points, weights[mine][:, used]
        return self.skin[bones]

    def base_from(self, action, frame):
        """Author from a frame of an existing action."""
        self.obj.data.pose_position = "POSE"
        data = self.obj.animation_data or self.obj.animation_data_create()
        for track in data.nla_tracks:
            track.mute = True
        data.action = bpy.data.actions[action]
        data.action_slot = data.action.slots[0]
        bpy.context.scene.frame_set(frame)
        self.base = {b.name: b.matrix.copy() for b in self.obj.pose.bones}
        data.action = None

    def missed(self, what, by):
        """Note how far something fell short of its target, for ``write`` to report."""
        if by > max(self.misses.get(what, 0), 0.002):
            self.misses[what] = by

    def write(self, name, seconds, frame):
        """Bake an action named ``name`` from ``frame(t)``, which returns a Pose, at FPS
        keys a second."""
        self.misses = {}
        action = bpy.data.actions.new(name)
        data = self.obj.animation_data or self.obj.animation_data_create()
        data.action = action
        for b in self.obj.pose.bones:
            b.rotation_mode = "QUATERNION"
        last = {}
        n = round(seconds * FPS)
        for i in range(n + 1):
            pose = frame(i / FPS)
            for bone in self.order:
                up = self.parent[bone]
                held = self.rest[bone]
                if up:
                    held = pose.matrix(up) @ self.rest[up].inverted() @ held
                loc, rot, _ = (held.inverted() @ pose.matrix(bone)).decompose()
                if bone in last and rot.dot(last[bone]) < 0:
                    rot.negate()
                last[bone] = rot.copy()
                pb = self.obj.pose.bones[bone]
                pb.location, pb.rotation_quaternion, pb.scale = loc, rot, (1, 1, 1)
                for path in ("location", "rotation_quaternion", "scale"):
                    pb.keyframe_insert(path, frame=i, group=bone)
        track = data.nla_tracks.new()  # the glTF exporter writes the actions on tracks
        track.name = name
        track.strips.new(name, 0, action)
        track.mute = True
        data.action = None
        print(f"clip {name}: {n + 1} frames, {seconds:.2f} s")
        for what, by in self.misses.items():
            print(f"short: {what} by {by:.3f} m in {name}")


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def keyed(t, keys):
    """Values eased between keys [(time, {name: value})]; a name missing from a key keeps the
    value it had before it, and starts at 0."""
    state, before, t0 = {}, {}, keys[0][0]
    for when, values in keys:
        before = dict(state)
        state.update(values)
        if t <= when:
            w = ease((t - t0) / (when - t0)) if when > t0 else 1.0
            return {k: before.get(k, 0.0) + w * (v - before.get(k, 0.0)) for k, v in state.items()}
        t0 = when
    return state
