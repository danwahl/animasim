"""Runs inside CARLA 1.0's Unreal Editor (`-run=pythonscript`, see pack.sh): imports
each animal's FBX into the AnimaSim content pack and writes what it imported, with
the measured size, to a JSON file (print() does not reach the commandlet's output).

The job file (CARLA_PACK_JOB) lists {"name", "fbx"} per prop, the walkers (below) and a
"result" path.
Meshes go to /AnimaSim/Static/Dynamic/<name>/: the folder after Static is the
semantic label, and CARLA has no animal class, so Dynamic as in the 0.9 package.

The FBX importer makes each material an instance of an Interchange material that a
CARLA release does not ship: cooked into a pack, its shaders are not the release's and
the mesh does not draw. Each instance is reparented to CARLA's M_SimpleMaster with the
diffuse texture, or white tinted to the diffuse colour, so it uses the release's shaders.

Each walker ({"name", "fbx", "clips": [[clip, speed, from], ...], "capsule": [radius,
half height] m}) is a skeletal mesh in /AnimaSim/Walkers/<name>/ with a child of CARLA's BP_Walker,
so CARLA lists it as walker.pedestrian.<name> and drives it like a pedestrian. Its animation
blueprint plays the last clip whose "from" speed (m/s) the ground speed exceeds, the first
(Idle) at rest, and advances each moving clip at ground speed / its gait speed, which keeps the
planted feet still as in Isaac Sim.
"""

import json
import os
import traceback

import unreal

MASTER = "/Game/Carla/Static/GenericMaterials/000_Masters/M_SimpleMaster.M_SimpleMaster"
WALKER = "/Game/Carla/Blueprints/Walkers/BP_Walker"
STILL = 1.0  # cm/s, at or under which a walker idles
BLEND = 0.2  # s to change gait
SIZES = ((0.5, "Tiny"), (2.0, "Small"), (8.0, "Medium"), (float("inf"), "Big"))


def options():
    ui = unreal.FbxImportUI()
    ui.set_editor_property("import_mesh", True)
    ui.set_editor_property("import_as_skeletal", False)
    ui.set_editor_property("import_materials", True)
    ui.set_editor_property("import_textures", True)
    ui.set_editor_property("mesh_type_to_import", unreal.FBXImportType.FBXIT_STATIC_MESH)
    data = ui.static_mesh_import_data
    data.set_editor_property("combine_meshes", True)
    data.set_editor_property("generate_lightmap_u_vs", True)
    data.set_editor_property("auto_generate_collision", True)
    data.set_editor_property("import_uniform_scale", 1.0)
    return ui


def reparent(mi, master):
    """Make an Interchange FBX material instance an instance of CARLA's M_SimpleMaster."""
    lib = unreal.MaterialEditingLibrary
    tex = {
        str(v.parameter_info.name): v.parameter_value
        for v in mi.get_editor_property("texture_parameter_values")
    }
    vec = {
        str(v.parameter_info.name): v.parameter_value
        for v in mi.get_editor_property("vector_parameter_values")
    }
    lib.set_material_instance_parent(mi, master)
    # The importer overrides the blend mode to translucent, which UE5 lights flat;
    # clear it so the master's opaque mode applies.
    mi.set_editor_property(
        "base_property_overrides", unreal.MaterialInstanceBasePropertyOverrides()
    )
    for prop in ("texture_parameter_values", "vector_parameter_values", "scalar_parameter_values"):
        mi.set_editor_property(prop, [])
    if tex.get("DiffuseColorMap"):
        lib.set_material_instance_texture_parameter_value(mi, "Diffuse", tex["DiffuseColorMap"])
    else:
        lib.set_material_instance_vector_parameter_value(
            mi, "Tint Color", vec.get("DiffuseColor", unreal.LinearColor(1, 1, 1, 1))
        )
        lib.set_material_instance_scalar_parameter_value(mi, "Tint Intensity", 1.0)
    lib.update_material_instance(mi)
    unreal.EditorAssetLibrary.save_loaded_asset(mi)


def import_one(prop):
    dest = f"/AnimaSim/Static/Dynamic/{prop['name']}"
    # A reimport keeps the materials reparent() has changed, whose colours it would then miss.
    if unreal.EditorAssetLibrary.does_directory_exist(dest):
        unreal.EditorAssetLibrary.delete_directory(dest)
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", prop["fbx"])
    task.set_editor_property("destination_path", dest)
    task.set_editor_property("automated", True)
    task.set_editor_property("save", True)
    task.set_editor_property("replace_existing", True)
    task.set_editor_property("options", options())
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    master = unreal.load_asset(MASTER)
    meshes = []
    for path in unreal.EditorAssetLibrary.list_assets(dest, recursive=True, include_folder=False):
        asset = unreal.load_asset(path)
        if isinstance(asset, unreal.MaterialInstanceConstant):
            reparent(asset, master)
        elif isinstance(asset, unreal.StaticMesh):
            e = asset.get_bounds().box_extent
            dims = [round(2 * v / 100.0, 3) for v in (e.x, e.y, e.z)]
            size = next(s for limit, s in SIZES if max(dims) <= limit)
            meshes.append(
                {
                    "path": str(path).rsplit(".", 1)[0],
                    "dims_m": dims,
                    "size": size,
                    "materials": len(asset.static_materials),
                }
            )
    return {"name": prop["name"], "meshes": meshes}


def skeletal_options():
    ui = unreal.FbxImportUI()
    for k, v in (("import_mesh", True), ("import_as_skeletal", True), ("import_animations", True),
                 ("import_materials", True), ("import_textures", True),
                 ("mesh_type_to_import", unreal.FBXImportType.FBXIT_SKELETAL_MESH)):
        ui.set_editor_property(k, v)
    # The alpaca's, rat's and spider's clips are 24 fps and import at 30: snap each one's end to
    # a whole frame rather than drop it.
    data = ui.get_editor_property("anim_sequence_import_data")
    data.set_editor_property("snap_to_closest_frame_boundary", True)
    return ui


def link(a, b):
    if not unreal.BlueprintGraphPinLibrary.try_create_connection(a, b):
        raise RuntimeError(f"cannot link {a.get_pin_name()} to {b.get_pin_name()}")


def anim_blueprint(dest, skeleton, clips):
    """An AnimBlueprint (parent WalkerAnim, which CARLA's bone control expects) over
    [(AnimSequence, gait speed, speed it plays from)] (m/s), the first at rest. Speed is the
    pawn's horizontal speed in cm/s."""
    bel, pin = unreal.BlueprintEditorLibrary, unreal.BlueprintEditorLibrary.find_input_pin
    out = unreal.BlueprintEditorLibrary.find_output_pin
    f = unreal.AnimBlueprintFactory()
    f.set_editor_property("target_skeleton", skeleton)
    f.set_editor_property("parent_class", unreal.WalkerAnim)
    abp = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        "ABP_Walker", dest, unreal.AnimBlueprint, f
    )
    # Speed, and T<i> per moving clip; compiling once, as recompiling mid-build crashes the editor
    for var in ["Speed"] + [f"T{i}" for i in range(1, len(clips))]:
        bel.add_member_variable(abp, var, bel.get_basic_type_by_name("real"))
    bel.compile_blueprint(abp)
    ev = unreal.BlueprintGraphEditor.get_graph_editor(bel.find_event_graph(abp))
    pawn = ev.add_call_function_node("/Script/Engine.AnimInstance:TryGetPawnOwner")
    vel = ev.add_call_function_node("/Script/Engine.Actor:GetVelocity")
    size = ev.add_call_function_node("/Script/Engine.KismetMathLibrary:VSizeXY")
    setv = ev.add_set_member_variable_node("Speed")
    link(
        bel.find_then_pin(ev.find_event_node("BlueprintUpdateAnimation")),
        bel.find_execute_pin(setv),
    )
    link(out(pawn, "ReturnValue"), pin(vel, "self"))
    link(out(vel, "ReturnValue"), pin(size, "A"))
    link(out(size, "ReturnValue"), pin(setv, "Speed"))

    # Each moving clip's time advances at speed / its gait speed, wrapping at its length:
    # T += dt * Speed / gait, then T %= length.
    then = bel.find_then_pin(setv)
    dt = out(ev.find_event_node("BlueprintUpdateAnimation"), "DeltaTimeX")
    math = "/Script/Engine.KismetMathLibrary:"
    for i, (seq, v, _) in enumerate(clips[1:], 1):
        var = f"T{i}"
        mul = ev.add_call_function_node(math + "Multiply_DoubleDouble")
        div = ev.add_call_function_node(math + "Divide_DoubleDouble")
        add = ev.add_call_function_node(math + "Add_DoubleDouble")
        mod = ev.add_call_function_node(math + "Percent_FloatFloat")
        sett = ev.add_set_member_variable_node(var)
        link(dt, pin(mul, "A"))
        link(out(ev.add_get_member_variable_node("Speed"), "Speed"), pin(mul, "B"))
        link(out(mul, "ReturnValue"), pin(div, "A"))
        unreal.BlueprintGraphPinLibrary.set_pin_value(pin(div, "B"), str(v * 100))
        link(out(div, "ReturnValue"), pin(add, "A"))
        link(out(ev.add_get_member_variable_node(var), var), pin(add, "B"))
        link(out(add, "ReturnValue"), pin(mod, "A"))
        unreal.BlueprintGraphPinLibrary.set_pin_value(pin(mod, "B"), str(seq.get_play_length()))
        link(out(mod, "ReturnValue"), pin(sett, var))
        link(then, bel.find_execute_pin(sett))
        then = bel.find_then_pin(sett)

    ag = unreal.BlueprintGraphEditor.get_graph_editor(abp.get_animation_graphs()[0])
    speed = lambda: out(ag.add_get_member_variable_node("Speed"), "Speed")  # noqa: E731
    players = []
    for i, (seq, v, _) in enumerate(clips):
        kind = "Evaluate" if v > 0 else "Play"
        node = ag.create_node_from_name(
            f"Animation|Sequences|{kind}'{seq.get_name()}'", unreal.Vector2D(-900, 250 * i), []
        )
        if v > 0:
            link(out(ag.add_get_member_variable_node(f"T{i}"), f"T{i}"), pin(node, "ExplicitTime"))
        players.append(node)
    pose = out(players[0], "Pose")
    for (_, _, start), node in zip(clips[1:], players[1:], strict=True):
        blend = ag.create_node_from_name(
            "Animation|Blends|BlendPosesbybool", unreal.Vector2D(-300, 0), []
        )
        faster = ag.add_call_function_node(math + "Greater_DoubleDouble")
        link(speed(), pin(faster, "A"))
        link(out(faster, "ReturnValue"), pin(blend, "bActiveValue"))
        link(out(node, "Pose"), pin(blend, "BlendPose_0"))  # true
        link(pose, pin(blend, "BlendPose_1"))
        for name, node_, value in (
            ("B", faster, max(start * 100, STILL)),
            ("BlendTime_0", blend, BLEND),
            ("BlendTime_1", blend, BLEND),
        ):
            unreal.BlueprintGraphPinLibrary.set_pin_value(pin(node_, name), str(value))
        pose = out(blend, "Pose")
    link(pose, pin(abp.get_nodes_of_class(unreal.AnimGraphNode_Root)[0], "Result"))
    bel.compile_blueprint(abp)
    bad = [str(n.get_name()) for g in (ev, ag) for n in g.list_nodes_with_errors()]
    if bad:
        raise RuntimeError(f"ABP_Walker: nodes with errors {bad}")
    unreal.EditorAssetLibrary.save_loaded_asset(abp)
    return abp


def death_fallback(bp, death):
    """On death CARLA's AWalkerBase::Kill plays a human death animation (deterministic_ragdolls,
    the default) or ragdolls the mesh, and has no event to hook. The human animation cannot play
    on an animal skeleton, so from BeginPlay a timer re-armed every frame checks bAlive and, unless
    the mesh ragdolls, plays the animal's own `death` clip instead. A timer leaves BP_Walker's
    Tick, which does the foot traces, alone."""
    bel, pin, out = (
        unreal.BlueprintEditorLibrary,
        unreal.BlueprintEditorLibrary.find_input_pin,
        unreal.BlueprintEditorLibrary.find_output_pin,
    )
    eg = unreal.BlueprintGraphEditor.get_graph_editor(bel.find_event_graph(bp))

    def next_tick():
        node = eg.add_call_function_node(
            "/Script/Engine.KismetSystemLibrary:K2_SetTimerForNextTick"
        )
        unreal.BlueprintGraphPinLibrary.set_pin_value(pin(node, "FunctionName"), "CheckDeath")
        return bel.find_execute_pin(node)

    begin = eg.find_event_node("ReceiveBeginPlay") or eg.create_node_from_name(
        "Add Event|Event BeginPlay", unreal.Vector2D(0, 0), []
    )
    link(bel.find_then_pin(begin), next_tick())
    check = eg.add_custom_event_node("CheckDeath")
    alive, ragdoll = eg.add_branch_node(), eg.add_branch_node()
    mesh = lambda: out(eg.add_get_member_variable_node("Mesh"), "Mesh")  # noqa: E731
    sim = eg.add_call_function_node("/Script/Engine.SceneComponent:IsSimulatingPhysics")
    play = eg.add_call_function_node("/Script/Engine.SkeletalMeshComponent:PlayAnimation")
    link(bel.find_then_pin(check), bel.find_execute_pin(alive))
    link(out(eg.add_get_member_variable_node("bAlive"), "bAlive"), pin(alive, "Condition"))
    link(out(alive, "then"), next_tick())
    link(out(alive, "else"), bel.find_execute_pin(ragdoll))
    link(mesh(), pin(sim, "self"))
    link(out(sim, "ReturnValue"), pin(ragdoll, "Condition"))
    link(out(ragdoll, "else"), bel.find_execute_pin(play))
    link(mesh(), pin(play, "self"))
    unreal.BlueprintGraphPinLibrary.set_pin_value(pin(play, "NewAnimToPlay"), death.get_path_name())


def import_walker(walker):
    """The walker's skeletal mesh and its AnimSequences by name."""
    eal = unreal.EditorAssetLibrary
    dest = f"/AnimaSim/Walkers/{walker['name']}"
    if eal.does_directory_exist(dest):
        eal.delete_directory(dest)
    task = unreal.AssetImportTask()
    for k, v in (
        ("filename", walker["fbx"]),
        ("destination_path", dest),
        ("automated", True),
        ("save", True),
        ("replace_existing", True),
        ("options", skeletal_options()),
    ):
        task.set_editor_property(k, v)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    master = unreal.load_asset(MASTER)
    mesh, seqs = None, {}
    for path in eal.list_assets(dest, recursive=True, include_folder=False):
        asset = unreal.load_asset(path)
        if isinstance(asset, unreal.MaterialInstanceConstant):
            reparent(asset, master)
        elif isinstance(asset, unreal.SkeletalMesh):
            mesh = asset
        elif isinstance(asset, unreal.AnimSequence):
            seqs[str(asset.get_name())] = asset
    # The ragdoll's bodies, as the editor's import would make them (Interchange makes none).
    unreal.SkeletalMeshEditorSubsystem.create_physics_asset(mesh, True, 0)
    # A small animal's ragdoll may be one capsule, which once spinning rolls on at the solver's
    # spin limit: make a lone body the capsule's box, which tumbles and comes to rest.
    pa = mesh.get_editor_property("physics_asset")
    bodies = [
        b for b in (unreal.find_object(pa, f"SkeletalBodySetup_{i}") for i in range(256)) if b
    ]
    if len(bodies) == 1:
        geom = bodies[0].get_editor_property("agg_geom")
        (cap,) = geom.get_editor_property("sphyl_elems")
        r, length = cap.get_editor_property("radius"), cap.get_editor_property("length")
        box = unreal.KBoxElem()
        box.set_editor_properties(
            {
                "center": cap.get_editor_property("center"),
                "rotation": cap.get_editor_property("rotation"),
                "x": 2 * r,
                "y": 2 * r,
                "z": length + 2 * r,
            }
        )
        geom.set_editor_property("sphyl_elems", [])
        geom.set_editor_property("box_elems", [box])
        bodies[0].set_editor_property("agg_geom", geom)
        eal.save_loaded_asset(pa, only_if_is_dirty=False)
    eal.save_directory(dest, only_if_is_dirty=True, recursive=True)
    return mesh, seqs


def build_walker(walker, mesh, seqs):
    """The walker's AnimBlueprint and its child of BP_Walker. Runs after every import: in a
    commandlet the editor's node menu, which places the clip nodes, lists only the assets
    present at its first use."""
    eal, bel = unreal.EditorAssetLibrary, unreal.BlueprintEditorLibrary
    dest = f"/AnimaSim/Walkers/{walker['name']}"
    clips = []
    for clip, *speeds in walker["clips"]:
        (seq,) = [a for n, a in seqs.items() if n.endswith("_" + clip)]
        clips.append((seq, *speeds))
    abp = anim_blueprint(dest, mesh.get_editor_property("skeleton"), clips)

    bp = bel.create_blueprint_asset_with_parent(
        f"{dest}/BP_{walker['name']}", eal.load_blueprint_class(WALKER)
    )
    bel.compile_blueprint(bp)
    cdo = unreal.get_default_object(bp.generated_class())
    radius, half = (100 * x for x in walker["capsule"])
    cdo.get_editor_property("capsule_component").set_capsule_size(radius, half)
    skin = cdo.get_editor_property("mesh")
    skin.set_skeletal_mesh_asset(mesh)
    skin.set_editor_property("animation_mode", unreal.AnimationMode.ANIMATION_BLUEPRINT)
    skin.set_editor_property("anim_class", abp.generated_class())
    skin.set_editor_property("relative_location", unreal.Vector(0, 0, -half))
    skin.set_editor_property(
        "relative_rotation", unreal.Rotator(roll=0, pitch=0, yaw=walker.get("yaw", -90))
    )
    (death,) = [a for n, a in seqs.items() if n.endswith("_Death")]
    death_fallback(bp, death)
    bel.compile_blueprint(bp)
    bad = [
        str(n.get_name())
        for n in unreal.BlueprintGraphEditor.get_graph_editor(
            bel.find_event_graph(bp)
        ).list_nodes_with_errors()
    ]
    if bad:
        raise RuntimeError(f"BP_{walker['name']}: nodes with errors {bad}")
    eal.save_loaded_asset(bp)
    e = mesh.get_bounds().box_extent
    return {
        "name": walker["name"],
        "class": str(bp.generated_class().get_path_name()),
        "clips": [str(s.get_name()) for s, *_ in clips],
        "dims_m": [round(2 * v / 100.0, 3) for v in (e.x, e.y, e.z)],
    }


def main():
    job = json.load(open(os.environ["CARLA_PACK_JOB"]))
    unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous(["/AnimaSim"], True)
    result = {
        "engine": str(unreal.SystemLibrary.get_engine_version()),
        "props": [],
        "walkers": [],
        "errors": [],
    }
    for prop in job["props"]:
        try:
            result["props"].append(import_one(prop))
        except Exception:
            result["errors"].append({"name": prop["name"], "traceback": traceback.format_exc()})
    imported = []
    for walker in job.get("walkers", []):
        try:
            imported.append((walker, *import_walker(walker)))
        except Exception:
            result["errors"].append({"name": walker["name"], "traceback": traceback.format_exc()})
    for walker, mesh, seqs in imported:
        try:
            result["walkers"].append(build_walker(walker, mesh, seqs))
        except Exception:
            result["errors"].append({"name": walker["name"], "traceback": traceback.format_exc()})
    with open(job["result"], "w") as f:
        json.dump(result, f, indent=2)
    if result["errors"]:
        raise RuntimeError(f"{len(result['errors'])} import(s) failed; see {job['result']}")


main()
