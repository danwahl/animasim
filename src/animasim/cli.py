"""AnimaSim command-line interface."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import typer

from . import assets, config

app = typer.Typer(
    name="animasim",
    help="Port animal assets into robotics simulators.",
    no_args_is_help=True,
    add_completion=False,
)


def _resolve(name: str) -> config.Animal:
    try:
        return config.get(name)
    except KeyError as exc:
        raise typer.BadParameter(str(exc)) from None


def _require_pipeline(command: str, *modules: str) -> None:
    """Fail early with an install hint if the conversion toolchain isn't installed."""
    missing = [m for m in modules if importlib.util.find_spec(m) is None]
    if missing:
        typer.echo(
            f"`animasim {command}` needs the conversion toolchain. Install it with:\n"
            "    pip install 'animasim[pipeline]'   (or for dev: uv sync --extra pipeline)",
            err=True,
        )
        raise typer.Exit(code=1)


@app.command("list")
def list_animals() -> None:
    """List the animals known to the conversion pipeline."""
    header = (
        f"{'NAME':<12} {'RIG':<18} {'CLIPS':>5} {'HEIGHT_M':>9}  {'BBOX_WxLxH_M':<20} LICENCE"
    )
    typer.echo(header)
    typer.echo("-" * len(header))
    for animal in config.all_animals():
        w, length, h = animal.bbox_m
        typer.echo(
            f"{animal.name:<12} {animal.rig.name:<18} {animal.clip_count:>5} "
            f"{animal.real_height_m:>9.2f}  {f'{w:.2f} x {length:.2f} x {h:.2f}':<20} "
            f"{animal.source.licence}"
        )


@app.command()
def convert(
    animal: str = typer.Argument(..., help="Animal name (see `animasim list`)."),
    platforms: str = typer.Option(
        "esmini,mujoco,isaac", help="Comma-separated targets: esmini, mujoco, isaac."
    ),
    source: Path | None = typer.Option(None, help="Override the source pack directory."),
) -> None:
    """Convert a source animal into per-platform assets (runs Blender + osgconv in Docker)."""
    target = _resolve(animal)
    _require_pipeline("convert", "pygltflib")
    from . import pipeline

    pipeline.convert_animal(
        target,
        platforms=[p.strip() for p in platforms.split(",") if p.strip()],
        source_override=source,
    )


@app.command()
def shade(
    animal: str = typer.Argument(..., help="Animal name (see `animasim list`)."),
) -> None:
    """Add flat/smooth/textured shading variants to the animal's USD (after `run.sh convert`)."""
    target = _resolve(animal)
    _require_pipeline("shade", "pxr", "numpy")
    from . import shading

    typer.echo(f"{target.name}: shading variants {', '.join(shading.shade(target))}")


@app.command()
def validate(
    animal: str = typer.Argument(..., help="Animal name (see `animasim list`)."),
) -> None:
    """Validate generated artifacts (glTF/USD clip counts, USD shading, MJCF, OpenSCENARIO)."""
    target = _resolve(animal)
    _require_pipeline("validate", "pygltflib", "pxr", "lxml", "mujoco")
    from . import validators

    ok = validators.validate_animal(target)
    raise typer.Exit(code=0 if ok else 1)


@app.command()
def path(
    animal: str = typer.Argument(..., help="Animal name (see `animasim list`)."),
    format: str = typer.Option(
        "mjcf", "--format", "-f", help=f"Asset format: {', '.join(assets.FORMATS)}."
    ),
) -> None:
    """Print the path to a bundled asset, e.g. `animasim path deer -f usd`."""
    try:
        typer.echo(assets.get_asset(animal, format))
    except (KeyError, ValueError, FileNotFoundError) as exc:
        raise typer.BadParameter(str(exc)) from None


if __name__ == "__main__":  # pragma: no cover
    app()
