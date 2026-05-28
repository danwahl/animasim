"""Re-rig a source glTF in Blender and export a .glb, welding rigidly bone-parented meshes
into the skin (see rig.weld_bone_parented_meshes) so skeletal exports animate them.

Used by the pipeline only for animals whose source carries such a mesh (the stag's antlers);
single-mesh animals take the faster pygltflib repackage path. No scale is applied here — the
pipeline bakes real-world scale onto the glb afterwards, uniformly for every animal.

    blender --background --factory-startup --python export_glb.py -- --src IN.gltf --dst OUT.glb
"""

import argparse
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rig import weld_bone_parented_meshes  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
parser = argparse.ArgumentParser()
parser.add_argument("--src", required=True)
parser.add_argument("--dst", required=True)
args = parser.parse_args(argv)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=args.src)
weld_bone_parented_meshes()

os.makedirs(os.path.dirname(args.dst), exist_ok=True)
bpy.ops.export_scene.gltf(
    filepath=args.dst,
    export_format="GLB",
    export_skins=True,
    export_animations=True,
    export_animation_mode="ACTIONS",  # keeps every clip (verified: 13/13 for the hoofed rig)
    export_yup=True,
)
print(f"EXPORT_GLB_OK {args.dst}")
