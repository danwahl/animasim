from animasim import config
from animasim.validators import openscenario as osc

ESMINI = config.REPO_ROOT / "platforms" / "esmini"


def test_esmini_xml_is_wellformed():
    scenarios = sorted((ESMINI / "scenarios").glob("*.xosc"))
    assert scenarios, "no esmini scenarios found"
    for path in (
        *scenarios,
        ESMINI / "catalogs" / "AnimalCatalog.xosc",
        ESMINI / "roads" / "straight_500m.xodr",
    ):
        ok, msg = osc.validate_xml_wellformed(path)
        assert ok, msg
