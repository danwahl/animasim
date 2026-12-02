import pytest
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
    for animal in config.all_animals():
        assert len(set(animal.clips)) == animal.clip_count > 0
        assert animal.source.licence and animal.source.url and animal.source.retrieved
    assert config.get("deer").clip_count == 13
    assert config.get("wolf").clip_count == 12


def test_vendored_paths_are_unique():
    paths = [config.vendored_path(a, a.source.animated) for a in config.all_animals()]
    assert len(set(paths)) == len(paths)


def test_unpulled_lfs_asset_is_rejected(tmp_path, monkeypatch):
    from animasim import assets

    glb = tmp_path / "glb" / "deer.glb"
    glb.parent.mkdir()
    glb.write_text("version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 1\n")
    monkeypatch.setattr(config, "GENERATED_DIR", tmp_path)
    with pytest.raises(FileNotFoundError, match="git lfs pull"):
        assets.get_glb("deer")
    glb.write_bytes(b"glTF\x02\x00\x00\x00")
    assert assets.get_glb("deer") == glb
