import pytest

from animasim import config
from animasim.validators import usd


def test_deer_usd_preserves_all_clips_if_present():
    deer = config.get("deer")
    usd_path = config.generated_usd(deer)
    if not usd_path.exists():
        pytest.skip("deer.usd not generated (run platforms/isaacsim/run.sh convert)")
    ok, msg = usd.validate_usd_clips(usd_path, deer.clip_count)
    assert ok, msg
