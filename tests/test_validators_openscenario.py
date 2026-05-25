from animasim import config
from animasim.validators import openscenario as osc

ESMINI = config.REPO_ROOT / "platforms" / "esmini"


def test_esmini_xml_is_wellformed():
    for rel in (
        "scenarios/deer_crossing.xosc",
        "catalogs/AnimalCatalog.xosc",
        "roads/straight_500m.xodr",
    ):
        ok, msg = osc.validate_xml_wellformed(ESMINI / rel)
        assert ok, msg
