"""Per-animal corrections to a source, applied right after Blender imports it.

Every step that reads an animated source in Blender (export_glb.py, export_obj.py and
platforms/carla/prep_fbx.py) calls apply(), so each format carries the same correction. That
holds only for an animal whose formats come from Blender, so the pipeline refuses a FIXUPS
animal that ships its own OBJ, and sends each one through Blender for its glb. bpy is imported
inside the functions, so the pipeline can read FIXUPS without Blender.
"""


def _skinned_mesh():
    import bpy

    return next(o for o in bpy.data.objects if o.type == "MESH" and o.visible_get()
                and any(m.type == "ARMATURE" for m in o.modifiers))


# A rat's eye: its centre RAT_EYE_BACK of the way from the nose tip back to the centre of the
# ear, RAT_EYE_OUT of the way from the midline to the edge of the head, and RAT_EYE_SIZE of the
# nose-to-ear distance across. Photographs put it at 0.52 and 0.5; on this low-poly head those
# sit high on the forehead, so the eye is placed forward and out, on the slope of the snout.
RAT_EYE_BACK, RAT_EYE_OUT, RAT_EYE_SIZE = 0.44, 0.75, 0.135


def rat_eyes():
    """The rat has no eyes. Give it a rat's: a round black bead on each side of the
    head at RAT_EYE_*, weighted to the Head bone."""
    import bmesh
    import bpy
    from mathutils import Matrix, Vector
    from mathutils.bvhtree import BVHTree

    for o in bpy.data.objects:
        if o.type == "ARMATURE":
            o.data.pose_position = "REST"
    bpy.context.view_layer.update()
    rat = _skinned_mesh()
    to_world = rat.matrix_world
    verts = rat.data.vertices

    # The head faces -Y. The ears are the Pink faces skinned to the Neck bone.
    nose = min((to_world @ v.co).y for v in verts)
    pink, neck = rat.data.materials.find("Pink"), rat.vertex_groups["Neck"].index
    ear = [to_world @ verts[i].co
           for i in {i for f in rat.data.polygons if f.material_index == pink for i in f.vertices}
           if any(e.group == neck and e.weight > 0.5 for e in verts[i].groups)]
    ear_y = sum(p.y for p in ear) / len(ear)
    y = nose + RAT_EYE_BACK * (ear_y - nose)
    radius = RAT_EYE_SIZE * (ear_y - nose) / 2

    tree = BVHTree.FromObject(rat, bpy.context.evaluated_depsgraph_get())
    to_local = to_world.inverted()

    def cast(origin, direction):
        hit, n, _, _ = tree.ray_cast(to_local @ Vector(origin),
                                     to_local.to_3x3() @ Vector(direction))
        if hit is None:
            raise SystemExit(f"rat_eyes: no head surface along {direction} at y={y:.3f}")
        return to_world @ hit, (to_world.to_3x3() @ n).normalized()

    # The eye sits on the head's upper flank, where a ray straight down lands.
    middle = (cast((0, y, 100), (0, 0, -1))[0].z + cast((0, y, -100), (0, 0, 1))[0].z) / 2
    edge = cast((100, y, middle), (-1, 0, 0))[0].x
    hit, normal = cast((RAT_EYE_OUT * edge, y, 100), (0, 0, -1))

    # A sphere centred on the surface and flattened along its normal, so it bulges 0.3 of its
    # radius, like an eye.
    align = Vector((0, 0, 1)).rotation_difference(normal).to_matrix().to_4x4()
    place = (Matrix.Translation(hit) @ align @ Matrix.Diagonal((1, 1, 0.3, 1))
             @ Matrix.Scale(radius, 4))
    mirror = Matrix.Scale(-1, 4, (1, 0, 0))

    me = bpy.data.meshes.new("RatEyes")
    bm = bmesh.new()
    for side in (place, mirror @ place):
        made = bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=8, radius=1,
                                         matrix=side)
        if side is not place:
            bmesh.ops.reverse_faces(bm, faces=list({f for v in made["verts"]
                                                    for f in v.link_faces}))
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(me)
    bm.free()

    material = bpy.data.materials.new("Eyes_Black")
    material.use_nodes = True
    bsdf = material.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.005, 0.005, 0.005, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.25
    me.materials.append(material)

    eyes = bpy.data.objects.new("RatEyes", me)
    bpy.context.scene.collection.objects.link(eyes)
    eyes.vertex_groups.new(name="Head").add(range(len(me.vertices)), 1.0, "REPLACE")
    bpy.ops.object.select_all(action="DESELECT")
    eyes.select_set(True)
    rat.select_set(True)
    bpy.context.view_layer.objects.active = rat
    bpy.ops.object.join()
    for o in bpy.data.objects:
        if o.type == "ARMATURE":
            o.data.pose_position = "POSE"


def spider_eyes():
    """The spider's eight eyes are dark red in the source; a black widow's are black. They
    keep the spider's gloss (animasim.shading.TEXTURES), so they read as highlights."""
    import bpy

    bsdf = next(n for n in bpy.data.materials["Material.001"].node_tree.nodes
                if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (0.005, 0.005, 0.005, 1.0)


FIXUPS = {"rat": rat_eyes, "spider": spider_eyes}


def apply(animal: str) -> None:
    if animal in FIXUPS:
        FIXUPS[animal]()
