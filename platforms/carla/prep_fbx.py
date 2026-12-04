"""Bake a vendored source FBX (or glTF/glb) into a CARLA-ready static-prop FBX.

Runs inside Blender (headless) via prep.sh. CARLA props are static meshes, so this drops
the skeleton and bakes the three things CARLA can't fix at import: real-world scale, an
upright Z-up stance, and an origin at the feet (so the prop spawns standing on the ground).

    blender --background --factory-startup --python prep_fbx.py -- --src IN --dst OUT.fbx
"""

import argparse
import math
import os
import sys

import bpy
import mathutils

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "..", "src", "animasim", "blender"))
from rig import weld_bone_parented_meshes  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
parser = argparse.ArgumentParser()
parser.add_argument("--src", required=True)
parser.add_argument("--dst", required=True)
parser.add_argument("--height", type=float, default=1.4, help="target standing height (m)")
args = parser.parse_args(argv)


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
bpy.ops.object.select_all(action="DESELECT")
for m in meshes:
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
    if obj.type == "ARMATURE":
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

os.makedirs(os.path.dirname(args.dst), exist_ok=True)
bpy.ops.export_scene.fbx(
    filepath=args.dst,
    use_selection=True,
    object_types={"MESH"},
    apply_unit_scale=True,
    apply_scale_options="FBX_SCALE_ALL",
    bake_space_transform=True,  # bake axis into the mesh for a clean UE import
    axis_forward="-Y",
    axis_up="Z",
    mesh_smooth_type="FACE",
    path_mode="COPY",
)

lo, hi = mesh_bbox(mesh)
print(f"PREP_OK size={[round(hi[i] - lo[i], 4) for i in range(3)]} feet_z={round(lo[2], 4)}")
