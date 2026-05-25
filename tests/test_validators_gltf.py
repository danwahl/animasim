from animasim import config
from animasim.validators import gltf


def test_deer_glb_preserves_all_clips():
    deer = config.get("deer")
    ok, msg = gltf.validate_glb_clips(deer)
    assert ok, msg


def test_deer_glb_clip_names_match_registry():
    deer = config.get("deer")
    names = set(gltf.glb_animation_names(config.generated_glb(deer)))
    assert names == set(deer.clips)
