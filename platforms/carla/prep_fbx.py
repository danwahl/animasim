"""Bake a vendored source FBX (or glTF/glb) into a CARLA-ready static-prop FBX.

Runs inside Blender (headless) via prep.sh. CARLA props are static meshes, so this drops
the skeleton and bakes the three things CARLA can't fix at import: real-world scale, an
upright Z-up stance, and an origin at the feet (so the prop spawns standing on the ground).

A second FBX, for CARLA's import, goes to --textured-dst with its textures beside it (the FBX
names them without a path). UE's FBX import sets material inputs other than base colour only
from a texture, so each material gets a flat roughness texture there, or it would import at
UE's glossy default.
With --fur, the named materials also get box UVs, or keep the source's own, and get a colour
texture per material, the base colour times the shared detail texture over its mean, as
animasim.shading's fur does; UE's import cannot multiply a texture by a colour, so the colour is
baked in. --dst stays untextured, so
it is complete on its own.

    blender --background --factory-startup --python prep_fbx.py -- --src IN --dst OUT.fbx \
        --animal NAME --textured-dst DIR/SM.fbx \
        [--fur '[{"materials": [...], "span_m": S, "mean": M, "detail": PNG}]']
"""

import argparse
import json
import math
import os
import sys

import bpy
import mathutils

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "..", "src", "animasim", "blender"))
from fixups import apply as apply_fixups  # noqa: E402
from rig import weld_bone_parented_meshes  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
parser = argparse.ArgumentParser()
parser.add_argument("--src", required=True)
parser.add_argument("--dst", help="the untextured static FBX (not with --skinned)")
parser.add_argument("--animal", required=True, help="registry name, for fixups.apply")
parser.add_argument("--height", type=float, default=1.4, help="target standing height (m)")
parser.add_argument(
    "--paw-scrapes",
    default="",
    help="comma-separated clips to remove the paw scrape from (pipeline.PAW_SCRAPES)",
)
parser.add_argument(
    "--fur",
    help="JSON list: fur material names, span_m (null: the source's UVs), detail texture, its mean",
)
parser.add_argument(
    "--textured-dst", required=True, help="the FBX for CARLA's import; its textures go beside it"
)
parser.add_argument(
    "--skinned",
    action="store_true",
    help="keep the skeleton and every clip, for a CARLA walker; writes --textured-dst only",
)
args = parser.parse_args(argv)
if not args.skinned and not args.dst:
    parser.error("--dst is required without --skinned")
fur = json.loads(args.fur) if args.fur else []


def mesh_bbox(obj):
    lo = [1e9] * 3
    hi = [-1e9] * 3
    for corner in obj.bound_box:
        world = obj.matrix_world @ mathutils.Vector(corner)
        for i in range(3):
            lo[i] = min(lo[i], world[i])
            hi[i] = max(hi[i], world[i])
    return lo, hi


bpy.ops.wm.read_factory_settings(use_empty=True)
# Both importers stand the Y-up source up to Z-up, in the same frame.
if args.src.endswith(".fbx"):
    bpy.ops.import_scene.fbx(filepath=args.src)
else:
    bpy.ops.import_scene.gltf(filepath=args.src)
apply_fixups(args.animal)

# Rebind any rigidly bone-parented mesh (the stag's antlers) as a weight-1 skin of its bone, so
# it's carried + correctly placed here and a future skinned CARLA export would animate it.
weld_bone_parented_meshes()

# A static prop is geometry only at rest pose: bake every mesh to world space, merge them into
# one, then drop the armature (else UE imports a skeletal mesh). For a single-mesh animal this
# bakes an identity transform (a no-op) and skips the join.
# The glTF importer adds hidden bone-shape meshes; keep only the visible ones.
for o in [o for o in bpy.data.objects if o.type == "MESH" and not o.visible_get()]:
    bpy.data.objects.remove(o, do_unlink=True)
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None) if args.skinned else None
if arm:
    # Pose the rig at rest while the mesh is prepared and measured.
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
bpy.ops.object.select_all(action="DESELECT")
for m in meshes:
    if not args.skinned:
        m.modifiers.clear()
    world = m.matrix_world.copy()
    m.parent = None
    m.matrix_world = world
    m.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
if len(meshes) > 1:
    bpy.ops.object.join()
mesh = bpy.context.view_layer.objects.active
for obj in list(bpy.data.objects):
    if obj.type == "ARMATURE" and obj is not arm:
        bpy.data.objects.remove(obj, do_unlink=True)

# Weld the source's per-face vertices and shade smooth, keeping edges sharper than CREASE_DEG
# (hooves, horns) creased: the same rule as animasim.shading. The export below writes
# smoothing groups from those sharp edges. The source marks every edge sharp, so drop those.
CREASE_DEG = 80.0
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.remove_doubles(threshold=1e-6)
bpy.ops.object.mode_set(mode="OBJECT")
if mesh.data.has_custom_normals:
    bpy.ops.mesh.customdata_custom_splitnormals_clear()
bpy.ops.object.shade_smooth_by_angle(angle=math.radians(CREASE_DEG), keep_sharp_edges=False)

# Pick out the fur materials before the renames below. glTF writes Blender's "Material.001" as
# "Material_001", the form animasim.shading uses.
fur_mats = {m: f for f in fur for m in bpy.data.materials
            if m.name.replace(".", "_") in f["materials"]}
if len(fur_mats) != sum(len(f["materials"]) for f in fur):
    raise SystemExit(f"fur {fur} vs {[m.name for m in bpy.data.materials]}")

# Rename materials whose source names CARLA's prop importer rejects (substring "light"
# or "sign", case-insensitive — known to hit the Quaternius hoofed-rig materials). The
# sanity check after raises hard if any new offender slips through, so a future animal
# can't silently drop on import.
for old, new in {"Eye_Lighter": "Eye_Glint", "Main_Light": "Main_Pale"}.items():
    mat = bpy.data.materials.get(old)
    if mat:
        mat.name = new
_FORBIDDEN = ("light", "sign")
remaining = [m.name for m in bpy.data.materials if any(s in m.name.lower() for s in _FORBIDDEN)]
if remaining:
    raise SystemExit(f"materials still triggering CARLA's substring filter: {remaining}")


def fcurves(action):
    """Every F-curve of an action, slotted (Blender 4.4+) or else legacy."""
    layers = getattr(action, "layers", ())
    if not layers:
        yield from getattr(action, "fcurves", ())
    for layer in layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                yield from bag.fcurves


def remove_paw_scrapes(clips):
    """animasim.pipeline._remove_paw_scrape on this rig's clips, so the walkers match the glb:
    between the still keys on either side of the scrape, each rotation and location key of
    FrontShoulder.L, of IKFrontLeg.L and of the bones under them becomes an interpolation from
    one to the other. The scrape is where FrontLowerLeg.L turns fastest, and spans the keys
    around that which turn more than half a degree."""
    import re

    import numpy as np

    if not clips:
        return
    leg, todo = set(), [arm.pose.bones["FrontShoulder.L"], arm.pose.bones["IKFrontLeg.L"]]
    while todo:
        bone = todo.pop()
        leg.add(bone.name)
        todo += bone.children
    for action in bpy.data.actions:
        clip = action.name.rsplit("|", 1)[-1]
        if clip not in clips:
            continue
        groups = {}
        for fc in fcurves(action):
            m = re.fullmatch(r'pose\.bones\["(.+)"\]\.(location|rotation_quaternion)', fc.data_path)
            if m and m[1] in leg:
                groups.setdefault((m[1], m[2]), []).append(fc)
        groups = {k: sorted(v, key=lambda fc: fc.array_index) for k, v in groups.items()}
        # The importer drops redundant keys, so sample every curve on the clip's frame grid.
        times = np.arange(action.frame_range[0], action.frame_range[1] + 1)

        def sample(group, times=times):
            return np.array([[fc.evaluate(t) for fc in group] for t in times])

        q = sample(groups["FrontLowerLeg.L", "rotation_quaternion"])
        turn = np.degrees(2 * np.arccos(np.clip(np.abs(np.sum(q[1:] * q[:-1], axis=1)), 0, 1)))
        if turn.max() < 10:
            raise ValueError(f"{clip}: FrontLowerLeg.L turns at most {turn.max():.1f} deg a frame")
        k0 = k1 = int(turn.argmax())
        while k0 > 0 and turn[k0 - 1] > 0.5:
            k0 -= 1
        while k1 < len(turn) - 1 and turn[k1 + 1] > 0.5:
            k1 += 1
        k0, k1 = max(k0 - 1, 0), min(k1 + 2, len(times) - 1)
        for (_, path), group in groups.items():
            keys = sample(group)
            if np.allclose(keys, keys[0]):
                continue
            a, b = keys[k0], keys[k1]
            if path == "rotation_quaternion" and np.dot(a, b) < 0:
                # the same rotations, with no sign flip across the held keys
                for fc in group:
                    for kp in fc.keyframe_points:
                        if kp.co[0] >= times[k1]:
                            for v in (kp.co, kp.handle_left, kp.handle_right):
                                v[1] = -v[1]
                b = -b
            u = ((times[k0 : k1 + 1] - times[k0]) / (times[k1] - times[k0]))[:, None]
            held = a + u * (b - a)
            if path == "rotation_quaternion":
                held /= np.linalg.norm(held, axis=1, keepdims=True)
            for i, fc in enumerate(group):
                inside = [kp for kp in fc.keyframe_points if times[k0] < kp.co[0] < times[k1]]
                for kp in inside[::-1]:
                    fc.keyframe_points.remove(kp)
                for t, v in zip(times[k0 : k1 + 1], held[:, i], strict=True):
                    kp = fc.keyframe_points.insert(t, v, options={"FAST"})
                    if t < times[k1]:  # the curve after the held keys keeps its interpolation
                        kp.interpolation = "LINEAR"
                fc.update()
        print(f"PREP removed the paw scrape from {clip} (keys {k0}-{k1})")


def close_loops():
    """End each Walk, Run and Gallop on its first pose. Some stop a frame short of it, a gap that
    animasim.clips blends over but Unreal, which plays keys alone, jumps."""
    for action in bpy.data.actions:
        if action.name.rsplit("|", 1)[-1] not in ("Walk", "Run", "Gallop"):
            continue
        start, end = action.frame_range
        curves = [(fc, fc.evaluate(start)) for fc in fcurves(action)]
        if max(abs(fc.evaluate(end) - first) for fc, first in curves) < 1e-4:
            continue
        for fc, first in curves:
            fc.keyframe_points.insert(end + 1, first)
        print(f"PREP closed the loop of {action.name}")


UNITS = 1.0  # Blender units per metre


def bake_rig():
    """Scale the rig to --height with its feet at z = 0 and apply the armature's transform, so
    the skeleton exports at unit scale. The rig is built in centimetres, Unreal's unit: a
    metre FBX imports with a x100 root bone, which scales every bone's frame and so hides
    the mesh from the physics asset generator. Bone location keys are in bone space, so a
    uniform scale multiplies them; rotations need nothing."""
    global UNITS
    UNITS = 100.0
    bpy.context.scene.unit_settings.scale_length = 1 / UNITS
    lo, hi = mesh_bbox(mesh)
    k = mathutils.Matrix.Diagonal((*[UNITS * args.height / (hi[2] - lo[2])] * 3, 1.0))
    arm_world, mesh_world = arm.matrix_world.copy(), mesh.matrix_world.copy()
    arm.parent = None
    arm.matrix_world = k @ arm_world
    mesh.parent = None
    mesh.matrix_world = k @ mesh_world
    bpy.context.view_layer.update()
    s = arm.matrix_world.to_scale()[0]
    bpy.ops.object.select_all(action="DESELECT")
    for o in (arm, mesh):
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    for action in bpy.data.actions:
        for fc in fcurves(action):
            if fc.data_path.startswith("pose.bones") and fc.data_path.endswith(".location"):
                for kp in fc.keyframe_points:
                    for co in (kp.co, kp.handle_left, kp.handle_right):
                        co[1] *= s
    lo, _ = mesh_bbox(mesh)
    for o in (arm, mesh):
        o.location.z -= lo[2]
    bpy.context.view_layer.update()
    bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)
    mesh.parent = arm
    arm.data.pose_position = "POSE"


if arm:
    remove_paw_scrapes(set(filter(None, args.paw_scrapes.split(","))))
    close_loops()
    bake_rig()
else:
    # Scale to real-world height, then apply so the size lives in the mesh data (no factor left).
    lo, hi = mesh_bbox(mesh)
    mesh.scale = [args.height / (hi[2] - lo[2])] * 3
    bpy.ops.object.select_all(action="DESELECT")
    mesh.select_set(True)
    bpy.context.view_layer.objects.active = mesh
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)

    # Origin to bottom-center (the feet), then to the world origin: spawning at z=0 stands it
    # on the ground.
    lo, hi = mesh_bbox(mesh)
    bpy.context.scene.cursor.location = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2])
    bpy.ops.object.origin_set(type="ORIGIN_CURSOR")
    mesh.location = (0, 0, 0)
    bpy.context.view_layer.update()


def bake_fur():
    """Box UVs on fur faces, in metres over span_m, unless they use the source's own; and a baked
    colour texture per material.
    Each face projects onto the plane of its dominant axis, with u along the body, as
    animasim.shading.box_uvs does in the source's frame."""
    import numpy as np

    me = mesh.data
    uv = me.uv_layers.active or me.uv_layers.new(name="UVMap")
    lo, hi = mesh_bbox(mesh)
    length = 0 if hi[0] - lo[0] > hi[1] - lo[1] else 1  # the body's horizontal long axis
    width = 1 - length
    planes = {width: (length, 2), 2: (length, width), length: (width, 2)}
    slots = {s.material: i for i, s in enumerate(mesh.material_slots)}
    spans = {slots[m]: f["span_m"] for m, f in fur_mats.items() if m in slots and f["span_m"]}
    for poly in me.polygons:
        if poly.material_index in spans:
            span = spans[poly.material_index]
            u, v = planes[max(range(3), key=lambda k: abs(poly.normal[k]))]
            for li in poly.loop_indices:
                co = me.vertices[me.loops[li].vertex_index].co
                uv.data[li].uv = (co[u] / UNITS / span, co[v] / UNITS / span)

    for m, f in fur_mats.items():
        det = bpy.data.images.load(f["detail"], check_existing=True)
        det.colorspace_settings.name = "Non-Color"
        w, h = det.size
        pixels = np.empty(w * h * 4, dtype=np.float32)
        det.pixels.foreach_get(pixels)
        detail = pixels.reshape(h, w, 4)[..., :1]
        bsdf = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        base = np.array(bsdf.inputs["Base Color"].default_value[:3], dtype=np.float32)
        lin = np.minimum(base / f["mean"] * detail, 1)
        rgb = np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * lin ** (1 / 2.4) - 0.055)
        img = bpy.data.images.new(f"T_{stem}_{m.name}", w, h)  # a byte image keeps values as set
        img.pixels.foreach_set(np.dstack([rgb, np.ones((h, w, 1), np.float32)]).ravel())
        img.filepath_raw = os.path.join(tex_dir, f"{img.name}.png")
        img.file_format = "PNG"
        img.save()
        tex = m.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = img
        m.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])


def matte():
    """A flat roughness texture on each Principled BSDF. UE wires FBX SpecularFactor, which is what
    Blender writes for a texture on Specular IOR Level, to Roughness; the texture on Roughness
    itself would land on Metallic. The pixel encodes ROUGHNESS in sRGB, UE's default for an
    imported texture; if UE reads it as linear it is 0.95, still matte."""
    img = bpy.data.images.new(f"T_{stem}_Roughness", 4, 4)
    v = 1.055 * ROUGHNESS ** (1 / 2.4) - 0.055
    img.pixels.foreach_set([v, v, v, 1.0] * 16)
    img.filepath_raw = os.path.join(tex_dir, f"{img.name}.png")
    img.file_format = "PNG"
    img.save()
    for m in bpy.data.materials:
        nodes = m.node_tree.nodes if m.node_tree else ()
        bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf:
            tex = m.node_tree.nodes.new("ShaderNodeTexImage")
            tex.image = img
            m.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Specular IOR Level"])


def export(dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if arm:
        bpy.ops.object.select_all(action="DESELECT")
        for o in (arm, mesh):
            o.select_set(True)
        bpy.ops.export_scene.fbx(
            filepath=dst,
            use_selection=True,
            object_types={"ARMATURE", "MESH"},
            apply_unit_scale=True,
            apply_scale_options="FBX_SCALE_ALL",
            axis_forward="-Y",
            axis_up="Z",
            add_leaf_bones=False,
            bake_anim=True,
            bake_anim_use_all_actions=True,
            bake_anim_use_nla_strips=False,
            mesh_smooth_type="FACE",
            path_mode="STRIP",
        )
        return
    bpy.ops.export_scene.fbx(
        filepath=dst,
        use_selection=True,
        object_types={"MESH"},
        apply_unit_scale=True,
        apply_scale_options="FBX_SCALE_ALL",
        bake_space_transform=True,  # bake axis into the mesh for a clean UE import
        axis_forward="-Y",
        axis_up="Z",
        mesh_smooth_type="FACE",
        path_mode="STRIP",  # textures by file name, beside the FBX
    )


ROUGHNESS = 0.9  # animasim.shading.ROUGHNESS
stem = os.path.splitext(os.path.basename(args.dst or args.textured_dst))[0]
tex_dir = os.path.dirname(args.textured_dst)
os.makedirs(tex_dir, exist_ok=True)
if not args.skinned:
    export(args.dst)
matte()
if fur:
    bake_fur()
export(args.textured_dst)

lo, hi = mesh_bbox(mesh)
print(
    f"PREP_OK size={[round((hi[i] - lo[i]) / UNITS, 4) for i in range(3)]}",
    f"feet_z={round(lo[2] / UNITS, 4)}",
)
