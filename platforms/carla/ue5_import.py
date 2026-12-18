"""Runs inside CARLA 1.0's Unreal Editor (`-run=pythonscript`, see pack.sh): imports
each animal's FBX into the AnimaSim content pack and writes what it imported, with
the measured size, to a JSON file (print() does not reach the commandlet's output).

The job file (CARLA_PACK_JOB) lists {"name", "fbx"} per animal and a "result" path.
Meshes go to /AnimaSim/Static/Dynamic/<name>/: the folder after Static is the
semantic label, and CARLA has no animal class, so Dynamic as in the 0.9 package.

The FBX importer makes each material an instance of an Interchange material that a
CARLA release does not ship: cooked into a pack, its shaders are not the release's and
the mesh does not draw. Each instance is reparented to CARLA's M_SimpleMaster with the
diffuse texture, or white tinted to the diffuse colour, so it uses the release's shaders.
"""

import json
import os
import traceback

import unreal

MASTER = "/Game/Carla/Static/GenericMaterials/000_Masters/M_SimpleMaster.M_SimpleMaster"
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


def main():
    job = json.load(open(os.environ["CARLA_PACK_JOB"]))
    unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous(["/AnimaSim"], True)
    result = {"engine": str(unreal.SystemLibrary.get_engine_version()), "props": [], "errors": []}
    for prop in job["props"]:
        try:
            result["props"].append(import_one(prop))
        except Exception:
            result["errors"].append({"name": prop["name"], "traceback": traceback.format_exc()})
    with open(job["result"], "w") as f:
        json.dump(result, f, indent=2)
    if result["errors"]:
        raise RuntimeError(f"{len(result['errors'])} import(s) failed; see {job['result']}")


main()
