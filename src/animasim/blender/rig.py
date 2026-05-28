"""Shared Blender (bpy) rigging helpers, imported by the headless export scripts in this
directory and by platforms/carla/prep_fbx.py. Pure bpy — no other deps — so it loads in
Blender's interpreter regardless of which entry script pulls it in.
"""

import bpy
import mathutils


def weld_bone_parented_meshes(report=print) -> list[str]:
    """Turn rigidly *bone-parented* meshes into proper skin so skeletal exports animate them.

    The Quaternius stag is the one animal whose antlers (``Stag_Horns``) are a separate mesh
    parented to the ``Head`` *bone* with no vertex weights — they follow the head by parenting
    alone. glTF/FBX faithfully reproduce that rigid attachment, but our skinned exports then
    treat the antlers as a static accessory the skeleton never drives (Isaac freezes them at
    rest; the CARLA static-prep dropped them outright). This rebinds any such mesh as a
    weight-1 skin of its parent bone — identical motion to bone-parenting, but now part of the
    skin, so a glTF/FBX skin export carries it. No-op for already armature-skinned meshes.

    Returns the names of the meshes that were welded.
    """
    welded: list[str] = []
    for obj in [o for o in bpy.data.objects if o.type == "MESH"]:
        arm = obj.parent
        if arm is None or arm.type != "ARMATURE" or obj.parent_type != "BONE":
            continue  # not a rigid bone attachment (already object-parented => skinned)
        bone = obj.parent_bone

        # Bake the current (rest-pose) world transform into the mesh, dropping the bone-parent.
        world = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = world
        bpy.context.view_layer.update()
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

        # Weight every vertex 1.0 to the parent bone's group.
        vg = obj.vertex_groups.get(bone) or obj.vertex_groups.new(name=bone)
        vg.add([v.index for v in obj.data.vertices], 1.0, "REPLACE")

        # Object-parent to the armature (without moving the baked geometry) + Armature modifier,
        # matching how the body mesh is bound. The modifier then deforms the verts by
        # pose(bone) @ rest(bone)^-1 — the rest pose is identity, so motion equals bone-parenting.
        obj.parent = arm
        obj.matrix_parent_inverse = arm.matrix_world.inverted()
        obj.matrix_basis = mathutils.Matrix()
        mod = obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = arm

        welded.append(obj.name)

    if welded:
        report(f"welded bone-parented meshes to skin: {welded}")
    return welded
