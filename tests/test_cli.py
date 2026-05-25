from typer.testing import CliRunner

from animasim import config
from animasim.cli import app

runner = CliRunner()


def test_list_runs_and_includes_deer():
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0
    assert "deer" in result.stdout


def test_unknown_animal_is_rejected():
    result = runner.invoke(app, ["convert", "giraffe"])
    assert result.exit_code != 0


def test_registry_is_consistent():
    animals = config.all_animals()
    assert len(animals) == 12
    for animal in animals:
        assert animal.rig in (config.RIG_HOOFED, config.RIG_CANINE)
        assert animal.clip_count == len(config.RIG_CLIPS[animal.rig])
    assert config.get("deer").clip_count == 13
    assert config.get("wolf").clip_count == 12
