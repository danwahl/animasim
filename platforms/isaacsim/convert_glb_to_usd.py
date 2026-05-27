"""Convert a glTF/GLB to USD inside Isaac Sim, preserving the skeleton and ALL animation
clips (UsdSkel). Run inside the container via `run.sh convert`:

    /isaac-sim/python.sh convert_glb_to_usd.py <input.glb> <output.usd>

Mirrors NVIDIA's omni.kit.asset_converter standalone sample (SimulationApp +
run_until_complete) so the skinned animation survives the conversion.
"""

import argparse
import asyncio
import os

parser = argparse.ArgumentParser(description="Convert glTF/GLB to USD (UsdSkel).")
parser.add_argument("input", help="Path to the input .glb/.gltf file.")
parser.add_argument("output", help="Path to write the .usd file.")
args = parser.parse_args()

try:
    from isaacsim import SimulationApp
except ImportError:  # older Isaac Sim layout
    from omni.isaac.kit import SimulationApp

# Asset conversion needs no rendering, so launch the lightweight base app (faster startup)
# and enable just the converter extension.
simulation_app = SimulationApp(
    {"headless": True}, experience="/isaac-sim/apps/isaacsim.exp.base.kit"
)

from isaacsim.core.utils.extensions import enable_extension  # noqa: E402

enable_extension("omni.kit.asset_converter")

import omni.kit.asset_converter as asset_converter  # noqa: E402


def _context() -> "asset_converter.AssetConverterContext":
    ctx = asset_converter.AssetConverterContext()
    ctx.ignore_animations = False  # keep all animation clips
    ctx.ignore_materials = False
    ctx.ignore_camera = True
    ctx.ignore_light = True
    ctx.merge_all_meshes = False
    return ctx


async def _convert(src: str, dst: str) -> None:
    task = asset_converter.get_instance().create_converter_task(src, dst, None, _context())
    ok = await task.wait_until_finished()
    if not ok:
        raise RuntimeError(
            f"asset conversion failed: {task.get_status()}: {task.get_error_message()}"
        )


# Known follow-up: the stag's antlers (Cube.001 in Stag.gltf) are a non-skinned mesh
# parented to the Head joint node — a "rigid attachment" rather than a vertex-skinned
# accessory. Isaac's converter preserves this as a separate static Xform chain that
# the SkelAnimation never drives, so the antlers freeze at rest pose while the head
# bobs around them. Stag is the only animal in the pack with this rigging shortcut
# (verified by scanning all 12 glTFs for primitives with no JOINTS_0 attribute). The
# clean fix is at the glb step (skin the antlers to Head with weight=1 before Isaac
# sees them); a USD post-process to UsdSkel.BindingAPI-bind the mesh works for joint
# selection but the geomBindTransform / Xform-inheritance interaction needs careful
# math we haven't nailed yet.


def main() -> None:
    src = os.path.abspath(args.input)
    dst = os.path.abspath(args.output)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    asyncio.get_event_loop().run_until_complete(_convert(src, dst))
    print(f"[animasim] wrote {dst}")


if __name__ == "__main__":
    main()
    simulation_app.close()
