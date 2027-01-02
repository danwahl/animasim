"""Build the chicken's source glb from nothing but this script: a white commercial hen, its mesh
lofted from cross-sections, its skeleton a bird's, and its clips from chicken_clips.py.

A bird's thigh is short and hidden under the feathers, and what looks like its knee, bending
backwards, is its ankle: the legs run Femur, Tibia, Metatarsus, Toes. Lengths are in metres.

    blender --background --factory-startup --python scripts/animals/build_chicken.py -- \
        --dst assets/source/animasim/glb/Chicken.glb
"""

import argparse
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from chicken_clips import write_clips  # noqa: E402
from pose import ease, new_scene  # noqa: E402

COLOURS = {
    "Feathers": (0.80, 0.77, 0.70),
    "Comb": (0.55, 0.020, 0.018),
    "EarLobe": (0.82, 0.79, 0.72),
    "Skin": (0.60, 0.36, 0.085),
    "Beak": (0.50, 0.30, 0.11),
    "Eyes_Iris": (0.62, 0.17, 0.015),
    "Eyes_Black": (0.005, 0.005, 0.005),
}

# The left side's are in SIDES, and mirrored.
BONES = {
    # name: (parent, head, tail)
    "Body": (None, (0, 0.035, 0.235), (0, -0.075, 0.235)),
    "Tail": ("Body", (0, 0.105, 0.265), (0, 0.205, 0.345)),
    "Neck1": ("Body", (0, -0.068, 0.236), (0, -0.106, 0.284)),
    "Neck2": ("Neck1", (0, -0.106, 0.284), (0, -0.120, 0.326)),
    "Neck3": ("Neck2", (0, -0.120, 0.326), (0, -0.127, 0.362)),
    "Head": ("Neck3", (0, -0.127, 0.362), (0, -0.175, 0.366)),
}
SIDES = {
    # The shoulder, the wrist, which folds to the front and below it, and the hand.
    "Wing1": ("Body", (0.060, -0.055, 0.285), (0.080, -0.050, 0.215)),
    "Wing2": ("Wing1", (0.080, -0.050, 0.215), (0.085, 0.020, 0.215)),
    "Wing3": ("Wing2", (0.080, -0.045, 0.213), (0.060, 0.120, 0.240)),
    "Femur": ("Body", (0.042, 0.040, 0.222), (0.050, -0.022, 0.178)),
    "Tibia": ("Femur", (0.050, -0.022, 0.178), (0.046, 0.045, 0.094)),
    "Metatarsus": ("Tibia", (0.046, 0.045, 0.094), (0.046, 0.012, 0.016)),
    "Toes": ("Metatarsus", (0.046, 0.012, 0.016), (0.046, -0.050, 0.008)),
    "HindToe": ("Toes", (0.046, 0.012, 0.011), (0.046, 0.040, 0.006)),
}

# The body, tail base to brow: centre (y, z), half-width, half-height.
BODY = [
    (0.158, 0.312, 0.014, 0.026), (0.132, 0.290, 0.038, 0.046), (0.095, 0.262, 0.061, 0.070),
    (0.055, 0.238, 0.077, 0.086), (0.010, 0.224, 0.086, 0.093), (-0.035, 0.224, 0.084, 0.090),
    (-0.072, 0.238, 0.073, 0.077), (-0.095, 0.262, 0.057, 0.060), (-0.108, 0.287, 0.043, 0.046),
    (-0.117, 0.312, 0.032, 0.035), (-0.124, 0.336, 0.0245, 0.027), (-0.132, 0.356, 0.0222, 0.0245),
    (-0.144, 0.367, 0.0208, 0.0225), (-0.158, 0.369, 0.0165, 0.018), (-0.168, 0.368, 0.010, 0.011),
]
WIDE, LONG = 0.11, 0.34  # metres a repeat of the feather texture spans; its length on quills
RINGS = 3  # drawn per stretch between the sections given, along a smooth curve through them
# Where along BODY each bone takes over from the one before it, and over how many stretches to
# either side. The neck takes over across the whole shoulder, so that it bends without a crease.
JOINTS = [("Tail", None, None), ("Body", 1.0, 1.0), ("Neck1", 6.0, 2.0), ("Neck2", 8.0, 1.5),
          ("Neck3", 9.6, 1.2), ("Head", 11.0, 0.9)]


def loft(bm, rings, sides, material, uv=None, seam=0.75):
    """A tube through rings of (centre, across, up): half-axis vectors of each ellipse.
    ``uv(i, turn, co)`` maps a corner on ring i, ``turn`` (0 to 1) of the way round from the
    seam, which is itself that far round from ``across`` towards ``up``."""
    loops = []
    for centre, across, up in rings:
        loops.append([
            bm.verts.new(Vector(centre) + Vector(across) * math.cos(a) + Vector(up) * math.sin(a))
            for a in (2 * math.pi * k / sides for k in range(sides))
        ])
    faces = []
    for i, (p, q) in enumerate(zip(loops, loops[1:], strict=False)):
        m = material(i) if callable(material) else material
        for k in range(sides):
            n = (k + 1) % sides
            face = bm.faces.new((p[k], p[n], q[n], q[k]))
            faces.append((face, m))
            if uv:
                layer = bm.loops.layers.uv.verify()
                a = (k / sides - seam) % 1.0
                for loop, ring, turn in zip(face.loops, (i, i, i + 1, i + 1),
                                            (a, a + 1 / sides, a + 1 / sides, a), strict=True):
                    loop[layer].uv = uv(ring, turn, loop.vert.co)
    last = material(len(loops) - 2) if callable(material) else material
    first = material(0) if callable(material) else material
    for i, m in ((0, first), (len(loops) - 1, last)):
        face = bm.faces.new(loops[i] if i else loops[i][::-1])
        faces.append((face, m))
        if uv:
            layer = bm.loops.layers.uv.verify()
            for loop in face.loops:
                turn = (loops[i].index(loop.vert) / sides - seam) % 1.0
                loop[layer].uv = uv(i, turn, loop.vert.co)
    for f, m in faces:
        f.material_index, f.smooth = m, True


def tube(bm, points, radii, sides, material, flat=1.0, across=(1, 0, 0), **kwargs):
    """A tube along points; ``flat`` squashes it along the normal to ``across``."""
    points = [Vector(p) for p in points]
    rings = []
    for i, p in enumerate(points):
        along = (points[min(i + 1, len(points) - 1)] - points[max(i - 1, 0)]).normalized()
        side = Vector(across)
        side = (side - along * side.dot(along)).normalized()
        r = radii[i]
        rings.append((p, side * r, along.cross(side) * r * flat))
    loft(bm, rings, sides, material, **kwargs)


class Builder:
    def __init__(self):
        self.objects = []
        self.materials = list(COLOURS)
        for name, rgb in COLOURS.items():
            m = bpy.data.materials.new(name)
            m.use_nodes = True
            bsdf = m.node_tree.nodes["Principled BSDF"]
            bsdf.inputs["Base Color"].default_value = (*rgb, 1)
            bsdf.inputs["Roughness"].default_value = 0.25 if name.startswith("Eyes") else 0.8
            m.diffuse_color = (*rgb, 1)

    def part(self, name, make, weights, mirror=False):
        """Add a mesh made by make(bm); ``weights(co)`` gives {bone: weight}. ``mirror`` adds
        its twin on the right, on the bones of that side."""
        for side in ("L", "R") if mirror else ("L",):
            bm = bmesh.new()
            make(bm)
            groups = [weights(v.co) for v in bm.verts]
            if side == "R":
                for v in bm.verts:
                    v.co.x = -v.co.x
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            me = bpy.data.meshes.new(name)
            for m in self.materials:
                me.materials.append(bpy.data.materials[m])
            bm.to_mesh(me)
            bm.free()
            obj = bpy.data.objects.new(f"{name}.{side}", me)
            bpy.context.scene.collection.objects.link(obj)
            for i, g in enumerate(groups):
                for bone, w in g.items():
                    if w > 1e-4:
                        bone = bone.replace(".L", f".{side}")
                        vg = obj.vertex_groups.get(bone) or obj.vertex_groups.new(name=bone)
                        vg.add([i], w, "REPLACE")
            self.objects.append(obj)

    def mat(self, name):
        return self.materials.index(name)


def blend(x, stops):
    """Weights shared between neighbouring bones along x: stops of (x, bone), ascending."""
    if x <= stops[0][0]:
        return {stops[0][1]: 1.0}
    for (a, p), (b, q) in zip(stops, stops[1:], strict=False):
        if x <= b:
            w = (x - a) / (b - a)
            return {p: 1 - w, q: w} if p != q else {p: 1.0}
    return {stops[-1][1]: 1.0}


def through(points, x):
    """The point at x (in points) on the Catmull-Rom curve through them."""
    i = min(int(x), len(points) - 2)
    t = x - i
    p = [Vector(points[min(max(i + k, 0), len(points) - 1)]) for k in (-1, 0, 1, 2)]
    return 0.5 * (2 * p[1] + (p[2] - p[0]) * t + (2 * p[0] - 5 * p[1] + 4 * p[2] - p[3]) * t**2
                  + (3 * p[1] - p[0] - 3 * p[2] + p[3]) * t**3)


def plumage(points, radii, around):
    """Feather UVs, in repeats of the texture, for a tube whose points run towards the feathers'
    roots: ``around`` repeats round it, and as many along it as keep them in proportion, so that
    the feathers are as big as the tube is wide and run down its length."""
    along = [0.0]
    for p, q, r, s in zip(points, points[1:], radii, radii[1:], strict=False):
        step = (Vector(q) - Vector(p)).length
        along.append(along[-1] + step * around / (2 * math.pi * max((r + s) / 2, 0.018)))
    return lambda i, turn, co: (along[i], around * turn)


def scales(points, repeat):
    """Scale UVs for a tube whose points run towards the claws: the texture goes once round, and
    repeats every ``repeat`` metres along."""
    along = [0.0]
    for p, q in zip(points, points[1:], strict=False):
        along.append(along[-1] - (Vector(q) - Vector(p)).length / repeat)
    return lambda i, turn, co: (along[i], turn)


def curve(points):
    """RINGS points per stretch of the curve through these."""
    return [through(points, i / RINGS) for i in range(RINGS * (len(points) - 1) + 1)]


def body_mesh(b):
    sides, where = 20, {}

    def make(bm):
        body = curve(BODY)
        rings = []
        for i, (y, z, w, h) in enumerate(body):
            a, c = body[max(i - 1, 0)], body[min(i + 1, len(body) - 1)]
            along = Vector((0, c[0] - a[0], c[1] - a[1])).normalized()
            rings.append(((0, y, z), Vector((w, 0, 0)), along.cross(Vector((1, 0, 0))) * -h))
        loft(bm, rings, sides, b.mat("Feathers"), seam=0.25,  # under the belly
             uv=plumage([r[0] for r in rings], [(p[2] + p[3]) / 2 for p in body], 4))
        where.update((tuple(v.co), i // sides / RINGS) for i, v in enumerate(bm.verts))

    def weights(co):
        x = where[tuple(co)]
        taken = [1.0]  # the share of each bone and those after it
        for _, joint, spread in JOINTS[1:]:
            t = min(max((x - joint) / (2 * spread) + 0.5, 0), 1)
            taken.append(min(t * t * (3 - 2 * t), taken[-1]))
        return {bone: t - after for (bone, *_), t, after
                in zip(JOINTS, taken, [*taken[1:], 0.0], strict=True)}

    b.part("Trunk", make, weights)


def tail_mesh(b):
    """A fan of overlapping feathers, each a flat tapered blade."""

    def make(bm):
        feathers = ((64, 0.104, 0.008), (53, 0.116, 0.016), (42, 0.112, 0.023),
                    (30, 0.098, 0.028), (16, 0.078, 0.028))
        # (along it, half-thickness): even, then rounding off to the tip
        shape = curve([(0, 0.0050), (0.35, 0.0056), (0.70, 0.0055), (0.86, 0.0048),
                       (0.95, 0.0033), (0.99, 0.0015), (1.0, 0.0003)])
        for n, (lift, length, spread) in enumerate(feathers):
            for side in (-1, 1):
                a = math.radians(lift)
                root = Vector((side * 0.008, 0.122, 0.280 + 0.018 * (lift - 38) / 24))
                along = Vector((side * spread / 0.10, math.cos(a), math.sin(a))).normalized()
                points = [root + along * length * t for t, _ in shape]
                wide = along.cross((1, 0, 0)).normalized()

                def vane(i, turn, co, root=root, along=along, wide=wide, n=n):
                    d = co - root
                    return -d.dot(along) / LONG, d.dot(wide) / WIDE + 0.37 * n

                tube(bm, points, [r for _, r in shape], 10, b.mat("Feathers"), flat=4.6, uv=vane)

    b.part("TailFeathers", make, lambda co: {"Tail": 1.0})


def flank(y, z):
    """The half-width of the body at a point on its side, seen from the side."""
    best = None
    for k in range(0, 181):
        p, q = through(BODY, k / 20), through(BODY, min(k / 20 + 0.05, 9.05))
        along = Vector((q[0] - p[0], q[1] - p[1])).normalized()
        d = Vector((y - p[0], z - p[1]))
        t = (d.x * along.y - d.y * along.x) / p[3]
        if abs(t) < 1.6 and (best is None or abs(d.dot(along)) < best[0]):
            best = abs(d.dot(along)), p[2] * math.sqrt(1 - min(abs(t), 0.8) ** 2)
    rump = 0.066 - 0.22 * max(y - 0.06, 0)  # the feathers carry on straight past the body
    return max(best[1] if best else 0, rump)


def wing_mesh(b):
    """The folded wing, laid over the flank: coverts over the arm, and separate flight feathers
    under them. Each feather hangs rigidly between two bones, so that opening the wing spreads
    the secondaries along the arm (Wing1 to Wing2) and fans the primaries (Wing2 to Wing3)."""
    shoulder, wrist = (SIDES[n][1][2] for n in ("Wing1", "Wing2"))

    def drape(bm):
        """Parts are made with x as the height off the flank."""
        for v in bm.verts:
            v.co.x += flank(v.co.y, v.co.z)

    def plate(stations):
        """Stations of y, z, half-height, height off the flank and half-thickness."""

        def make(bm):
            rings = [((off, y, z), Vector((thick, 0, 0)), Vector((0, -0.42 * h, h)))
                     for y, z, h, off, thick in curve(stations)]
            loft(bm, rings, 20, b.mat("Feathers"),
                 uv=lambda i, turn, co: (-co.y / WIDE, co.z / WIDE))
            drape(bm)

        return make

    def quill(root, tip, half, off, n):
        root, tip = Vector((off, *root)), Vector((off, *tip))
        along = tip - root
        wide = Vector((0, -along.z, along.y)).normalized()
        # Tilted, so that each lies over the next one out.
        side = (wide + Vector((-0.07, 0, 0))).normalized()
        thin = along.cross(side).normalized()

        def make(bm):
            shape = curve([(0, 0.7), (0.35, 1), (0.70, 1), (0.86, 0.80), (0.95, 0.48), (1, 0.05)])
            rings = [(root + along * t, side * half * r, thin * 0.0015 * min(1, 1.5 * r))
                     for t, r in shape]

            def vane(i, turn, co):
                d = co - root
                return -d.dot(along.normalized()) / LONG, d.dot(wide) / WIDE + 0.37 * n

            loft(bm, rings, 8, b.mat("Feathers"), uv=vane)
            drape(bm)

        return make

    def arm(co):
        out = min(max((shoulder - co.z) / (shoulder - wrist), 0), 1)
        return {"Wing1.L": 1 - out, "Wing2.L": out}

    b.part("WingCoverts", plate([
        (-0.080, 0.256, 0.010, 0.002, 0.0030), (-0.066, 0.254, 0.034, 0.004, 0.0055),
        (-0.032, 0.250, 0.050, 0.006, 0.0065), (0.008, 0.249, 0.053, 0.006, 0.0062),
        (0.042, 0.249, 0.047, 0.005, 0.0048), (0.070, 0.250, 0.035, 0.005, 0.0030),
        (0.092, 0.250, 0.020, 0.0045, 0.0020), (0.106, 0.250, 0.005, 0.004, 0.0008)]),
        arm, mirror=True)
    b.part("WingHand", plate([
        (-0.050, 0.221, 0.004, 0.001, 0.0016), (-0.038, 0.221, 0.011, 0.001, 0.0036),
        (-0.008, 0.222, 0.017, 0.001, 0.0034), (0.025, 0.224, 0.016, 0.001, 0.0022),
        (0.048, 0.226, 0.005, 0.001, 0.0008)]),
        lambda co: {"Wing2.L": 0.3, "Wing3.L": 0.7}, mirror=True)
    for n in range(6):
        k = n / 5
        b.part(f"Secondary{n}", quill((0.0, 0.284 - 0.066 * k), (0.122 + 0.032 * k,
                                                                0.268 - 0.022 * k),
                                      0.024, 0.003, n),
               lambda co, k=k: {"Wing1.L": 1 - 0.95 * k, "Wing2.L": 0.95 * k}, mirror=True)
    for n in range(7):
        k = n / 6
        b.part(f"Primary{n}", quill((-0.030 + 0.040 * k, 0.212 + 0.002 * k),
                                    (0.150 + 0.022 * k, 0.243 + 0.010 * k),
                                    0.0165, 0.001 - 0.002 * k, n + 6),
               lambda co, k=k: {"Wing2.L": 1 - k, "Wing3.L": k}, mirror=True)


def leg_mesh(b):
    knee, ankle, toe = (Vector(SIDES[n][1]) for n in ("Tibia", "Metatarsus", "Toes"))
    skin = b.mat("Skin")
    where = {}  # how far down the thigh each of its vertices is, in stretches from the hip

    def thigh(bm):
        top = Vector((0.040, 0.018, 0.225))
        points = [top, knee.lerp(top, 0.35) + Vector((0, 0.012, 0)), knee.lerp(ankle, 0.22),
                  knee.lerp(ankle, 0.55), knee.lerp(ankle, 0.82), knee.lerp(ankle, 0.95)]
        radii = [0.030, 0.046, 0.042, 0.028, 0.0155, 0.0085]
        line = curve([(*p, r) for p, r in zip(points, radii, strict=True)])[::-1]
        points, radii = [Vector(p[:3]) for p in line], [p[3] for p in line]
        tube(bm, points, radii, 16, b.mat("Feathers"), uv=plumage(points, radii, 2),
             flat=0.72, across=(0, 1, 0))  # narrow, to stay under the wing
        where.update((tuple(v.co), (len(line) - 1 - i // 16) / RINGS)
                     for i, v in enumerate(bm.verts))

    def thigh_weights(co):
        """Handed over along the tube, evenly round it, so that the knee bends without a fold."""
        t = min(max((where[tuple(co)] - 0.4) / 2.0, 0), 1)
        t = t * t * (3 - 2 * t)
        return {"Femur.L": 1 - t, "Tibia.L": t}

    up = (knee - ankle).normalized()

    def shank(bm):
        """From inside the feathers, round the hock and down into the pad of the foot."""
        points = [(ankle + up * 0.016, 0.0068), (ankle + up * 0.006, 0.0078),
                  (ankle + Vector((0, 0.0015, -0.004)), 0.0080), (ankle.lerp(toe, 0.22), 0.0064),
                  (ankle.lerp(toe, 0.60), 0.0056), (ankle.lerp(toe, 0.86), 0.0064),
                  (toe + Vector((0, -0.001, -0.001)), 0.0086),
                  (toe + Vector((0, -0.004, -0.0075)), 0.0098),
                  (toe + Vector((0, -0.005, -0.0135)), 0.0070)]
        line = curve([(*p, r) for p, r in points])
        points = [p[:3] for p in line]
        tube(bm, points, [p[3] for p in line], 12, skin, uv=scales(points, 0.042))

    def shank_weights(co):
        above = (co - ankle).dot(up)
        if above > -0.004:
            return blend(above, [(-0.004, "Metatarsus.L"), (0.008, "Tibia.L")])
        return blend(co.z - toe.z, [(-0.004, "Toes.L"), (0.010, "Metatarsus.L")])

    def toes(bm, which):
        """Toes of (spread, length, radius), each with a claw."""
        claw = b.mat("Beak")
        root = Vector((toe.x, toe.y - 0.003, 0.0095))
        for spread, length, r in which:
            a = math.radians(spread)
            along = Vector((math.sin(a), -math.cos(a), 0))
            # (along the toe, height, radius): thick at the root, low over the ground, and
            # thinning to the claw, which hooks down to it.
            line = curve([(0, 0.0095, r * 1.25), (length * 0.22, 0.0092, r * 1.12),
                          (length * 0.55, 0.0062, r * 0.96), (length * 0.88, 0.0052, r * 0.84),
                          (length, 0.0052, r * 0.62), (length + 0.007, 0.0044, r * 0.40),
                          (length + 0.013, 0.0014, 0.0008)])
            points = [root + along * d + Vector((0, 0, z - root.z)) for d, z, _ in line]
            tube(bm, points, [p[2] for p in line], 8, lambda i: claw if i >= 4 * RINGS else skin,
                 across=along.cross((0, 0, 1)),
                 uv=scales(points, 0.034), seam=0.25)  # under the toe

    b.part("Thigh", thigh, thigh_weights, mirror=True)
    b.part("Shank", shank, shank_weights, mirror=True)
    b.part("Foot", lambda bm: toes(bm, ((0, 0.057, 0.0056), (38, 0.046, 0.0050),
                                        (-42, 0.044, 0.0050))),
           lambda co: {"Toes.L": 1.0}, mirror=True)
    b.part("HindToe", lambda bm: toes(bm, ((166, 0.026, 0.0038),)),
           lambda co: {"HindToe.L": 1.0}, mirror=True)


def head_mesh(b):
    def head(co):
        return {"Head": 1.0}

    def beak(bm):
        tube(bm, [(0, -0.160, 0.367), (0, -0.172, 0.367), (0, -0.184, 0.3635), (0, -0.194, 0.357)],
             [0.0105, 0.0090, 0.0058, 0.0012], 8, b.mat("Beak"), flat=0.85)

    def comb(bm):
        """A single comb: a blade with five rounded points, the last standing free of the head
        and leaning over a little."""
        outline = [(-0.1740, 0.381), (-0.1715, 0.395), (-0.1680, 0.397), (-0.1620, 0.392),
                   (-0.1555, 0.408), (-0.1525, 0.408), (-0.1470, 0.398), (-0.1421, 0.415),
                   (-0.1395, 0.415), (-0.1339, 0.400), (-0.1279, 0.413), (-0.1253, 0.412),
                   (-0.1200, 0.398), (-0.1147, 0.405), (-0.1118, 0.403), (-0.1091, 0.395),
                   (-0.1072, 0.389)]
        foot = [(-0.1740, 0.370), (-0.1600, 0.380), (-0.1485, 0.383), (-0.1403, 0.383),
                (-0.1313, 0.379), (-0.1222, 0.376), (-0.1125, 0.381), (-0.1069, 0.386)]
        rings = []
        for y, top in curve([Vector(p) for p in outline]):
            i = max(j for j, (at, _) in enumerate(foot[:-1]) if at <= max(y, foot[0][0]))
            (a, za), (c, zc) = foot[i], foot[i + 1]
            low = za + (zc - za) * (y - a) / (c - a)
            lean = 0.007 * ease((y + 0.150) / 0.041)
            # Round the blade: (share of its height, half-width).
            section = [(0, 0.0), (0.05, 0.0042), (0.5, 0.0034), (0.85, 0.0020), (1, 0.0)]
            ring = [(up, wide) for up, wide in section] + [(up, -w) for up, w in section[3:0:-1]]
            rings.append([bm.verts.new((wide + lean * up**1.5, y, low + (top - low) * up))
                          for up, wide in ring])
        for p, q in zip(rings, rings[1:], strict=False):
            for k in range(len(p)):
                n = (k + 1) % len(p)
                bm.faces.new((p[k], p[n], q[n], q[k]))
        bm.faces.new(rings[0])
        bm.faces.new(rings[-1])
        for f in bm.faces:
            f.material_index, f.smooth = b.mat("Comb"), True

    def lobe(bm):
        """The white ear lobe, a flat oval below the ear: further below the eye than behind it."""
        m = (Matrix.Translation((0.0190, -0.1412, 0.3540)) @ Matrix.Rotation(-0.12, 4, "Z")
             @ Matrix.Rotation(0.35, 4, "X"))
        bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=8, radius=1,
                                  matrix=m @ Matrix.Diagonal((0.0026, 0.0056, 0.0042, 1)))
        for f in bm.faces:
            f.material_index, f.smooth = b.mat("EarLobe"), True

    def wattle(bm):
        line = curve([(0.006, -0.160, 0.358, 0.0045), (0.0085, -0.160, 0.348, 0.0085),
                      (0.0095, -0.158, 0.336, 0.0090), (0.0092, -0.157, 0.329, 0.0055),
                      (0.0090, -0.157, 0.3265, 0.0008)])
        tube(bm, [p[:3] for p in line], [p[3] for p in line], 14, b.mat("Comb"), flat=0.32,
             across=(0, 1, 0))

    def face(bm):
        """The bare red skin round the eye."""
        turn = Matrix.Rotation(math.radians(-14), 4, "Z")
        m = Matrix.Translation((0.0150, -0.152, 0.3685)) @ turn
        made = bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=10, radius=1,
                                         matrix=m @ Matrix.Diagonal((0.0055, 0.0125, 0.0095, 1)))
        for f in {f for v in made["verts"] for f in v.link_faces}:
            f.material_index, f.smooth = b.mat("Comb"), True

    def eye(bm):
        turn = Matrix.Rotation(math.radians(-14), 4, "Z")
        for name, r, out in (("Eyes_Iris", 0.0050, 0.0182), ("Eyes_Black", 0.0030, 0.0204)):
            m = Matrix.Translation((out, -0.1535, 0.3705)) @ turn @ Matrix.Diagonal((0.5, 1, 1, 1))
            made = bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=6, radius=r, matrix=m)
            for f in {f for v in made["verts"] for f in v.link_faces}:
                f.material_index, f.smooth = b.mat(name), True

    b.part("Beak", beak, head)
    b.part("Comb", comb, head)
    b.part("EarLobe", lobe, head, mirror=True)
    b.part("Wattle", wattle, head, mirror=True)
    b.part("Face", face, head, mirror=True)
    b.part("Eye", eye, head, mirror=True)


def armature():
    data = bpy.data.armatures.new("ChickenArmature")
    obj = bpy.data.objects.new("ChickenArmature", data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bones = dict(BONES)
    for name, (parent, head, tail) in SIDES.items():
        for side, s in (("L", 1), ("R", -1)):
            up = f"{parent}.{side}" if parent in SIDES else parent
            bones[f"{name}.{side}"] = (up, (s * head[0], *head[1:]), (s * tail[0], *tail[1:]))
    for name, (parent, head, tail) in bones.items():
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = head, tail
        bone.parent = data.edit_bones[parent] if parent else None
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :]
    parser = argparse.ArgumentParser()
    parser.add_argument("--dst", required=True)
    args = parser.parse_args(argv)
    new_scene()
    b = Builder()
    for mesh in (body_mesh, tail_mesh, wing_mesh, leg_mesh, head_mesh):
        mesh(b)
    arm = armature()
    bpy.ops.object.select_all(action="DESELECT")
    for o in b.objects:
        o.select_set(True)
    hen = b.objects[0]
    bpy.context.view_layer.objects.active = hen
    bpy.ops.object.join()
    hen.name = hen.data.name = "Chicken"
    # Feet on the ground, exactly.
    low = min(v.co.z for v in hen.data.vertices)
    for v in hen.data.vertices:
        v.co.z -= low
    hen.parent = arm
    hen.modifiers.new("Armature", "ARMATURE").object = arm
    write_clips(arm, hen)
    os.makedirs(os.path.dirname(os.path.abspath(args.dst)), exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=args.dst, export_format="GLB", export_skins=True,
                              export_animations=True, export_animation_mode="ACTIONS",
                              export_yup=True)
    print(f"BUILD_OK {args.dst} ({len(hen.data.vertices)} vertices, dropped {low:.4f} m)")


main()
