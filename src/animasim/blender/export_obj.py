"""Export an animated glTF's rest pose as a Y-up OBJ + MTL, for packs that ship no OBJ.

esmini and MuJoCo build from a static OBJ. Ultimate Animated Animals ships one per animal;
for a source with only a glTF, this script exports one in the glTF's frame and units, so the
scale the pipeline derives from the OBJ also fits the glb. Each material's base colour
becomes its MTL ``Kd``.

    blender --background --factory-startup --python export_obj.py -- --src IN.glb --dst OUT.obj \
        --animal NAME
"""

import argparse
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fixups import apply as apply_fixups  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
parser = argparse.ArgumentParser()
parser.add_argument("--src", required=True)
parser.add_argument("--dst", required=True)
parser.add_argument("--animal", required=True, help="registry name, for fixups.apply")
args = parser.parse_args(argv)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=args.src)
apply_fixups(args.animal)

for arm in (o for o in bpy.data.objects if o.type == "ARMATURE"):
    arm.data.pose_position = "REST"

# Blender's glTF importer adds hidden bone-shape meshes; export only the visible ones.
bpy.ops.object.select_all(action="DESELECT")
for obj in bpy.data.objects:
    if obj.type == "MESH" and obj.visible_get():
        obj.select_set(True)

os.makedirs(os.path.dirname(os.path.abspath(args.dst)), exist_ok=True)
bpy.ops.wm.obj_export(
    filepath=args.dst,
    export_selected_objects=True,
    export_animation=False,
    apply_modifiers=True,
    export_uv=False,
    export_normals=True,
    export_materials=True,
    forward_axis="NEGATIVE_Z",
    up_axis="Y",
)
print(f"EXPORT_OBJ_OK {args.dst}")
