"""Which gait goes with which speed."""

import pytest

from animasim import config, gaits, hulls


def test_stride_rate_matches_the_paper():
    # Heglund & Taylor (1988), Table 4: at the slowest gallop, 7.7/s for a 29 g mouse and
    # 1.9/s for a 680 kg horse, each within the fit's scatter.
    assert gaits.stride_rate(0.029) == pytest.approx(7.7, rel=0.1)
    assert gaits.stride_rate(680) == pytest.approx(1.9, rel=0.2)


@pytest.mark.parametrize("animal", config._ANIMALS, ids=lambda a: a.name)
def test_each_gait_covers_its_own_speed(animal):
    # Each clip's own speed falls in its range, so there it plays at its own rate.
    for clip, gait in hulls.load(animal)["gaits"].items():
        assert gaits.at(animal, gait["speed"]) == (clip, pytest.approx(1.0))
        assert gaits.at(animal, 0.95 * gait["speed"])[0] == clip


@pytest.mark.parametrize("animal", config._ANIMALS, ids=lambda a: a.name)
def test_the_change_of_gait_is_even(animal):
    # At the change, the slower gait's strides are as much too quick as the faster's too slow,
    # unless that is too near the faster's own speed.
    loops, r = hulls.load(animal)["loops"], gaits.ranges(animal)
    natural = gaits.natural_rate(animal)
    for (slow, (_, v0)), (fast, (change, v1)) in zip(r.items(), list(r.items())[1:], strict=False):
        quick, lazy = change / v0 / loops[slow], change / v1 / loops[fast]
        capped = change == pytest.approx(gaits.MARGIN * v1)
        assert capped or quick / natural == pytest.approx(natural / lazy)
        assert change <= gaits.MARGIN * v1 and quick / natural <= natural / lazy * (1 + 1e-9)
        assert gaits.at(animal, change * 0.99)[0] == slow
        assert gaits.at(animal, change * 1.01)[0] == fast


def test_at_rest_it_idles_and_a_deer_walks_across_a_road():
    assert gaits.at("deer", 0.0) == ("Idle", 1.0)
    assert gaits.at("deer", 2.0) == ("Walk", pytest.approx(2.34, abs=0.05))
    assert gaits.at("deer", 6.0)[0] == "Gallop"
    assert gaits.ranges("deer")["Gallop"][0] == pytest.approx(3.17, abs=0.02)  # the README's 3.2


def test_a_hen_breaks_into_a_run_as_birds_do():
    change, hip = gaits.ranges("chicken")["Run"][0], 0.222  # m
    assert change == pytest.approx(0.98, abs=0.01)  # docs/animals.md's
    assert 0.4 < change**2 / (9.81 * hip) < 0.6  # its Froude number (Hancock et al. 2007)
