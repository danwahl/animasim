"""The injury scorer on synthetic contacts with known answers."""

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from animasim.injury import GRAVITY, RAT, Body, Contact, Scorer, crush

DT = 1 / 250
RAT_AT = np.array([0.0, 0.0, 0.03])
STILL = Body(RAT_AT, np.zeros(3))
X = np.array([1.0, 0.0, 0.0])
Z = np.array([0.0, 0.0, 1.0])


def run(scorer, steps):
    """Feed (contacts, others_before, others_after) per step, the rat held still; all records."""
    out = []
    for contacts, before, after in steps:
        out += scorer.step(DT, contacts, STILL, STILL, before, after)
    return out + scorer.close()


def strike(u, j, u_after, other="block", at=RAT_AT + 0.05 * X):
    """One step of a body closing on the still rat along -x at u, slowed to u_after by impulse j."""
    return (
        [Contact(other, at, X, -j * X)],
        {other: Body(at, -u * X)},
        {other: Body(at, -u_after * X)},
    )


def press(force, other="plate"):
    """One step of a static plate pressing down on the rat with force, the ground holding it up."""
    top, bottom = RAT_AT + 0.03 * Z, RAT_AT - 0.03 * Z
    plate = Body(top, np.zeros(3))
    return (
        [
            Contact(other, top, Z, -force * DT * Z),
            Contact("ground", bottom, Z, (force + RAT.mass * GRAVITY) * DT * Z),
        ],
        {other: plate},
        {other: plate},
    )


def kinds(records, kind):
    return [r for r in records if r["kind"] == kind]


def test_standing_rat_reads_nothing():
    rest = (
        [
            Contact("ground", RAT_AT - [x, 0.0, 0.03], Z, RAT.mass * GRAVITY * DT / 2 * Z)
            for x in (-0.02, 0.02)
        ],
        {},
        {},
    )
    scorer = Scorer()
    (contact,) = run(scorer, [rest] * 250)
    assert contact["static"] and contact["energy_j"] == 0 and contact["clamp_n"] == 0
    assert scorer.injury is None


@pytest.mark.parametrize("rebound", [0.0, 0.5, 1.0])
def test_one_step_strike_does_half_mu_u_squared(rebound):
    # A 0.3 kg block at 2 m/s into a free 0.3 kg rat: mu = 0.15 kg, so 0.3 J whatever it bounces.
    u, mu = 2.0, 0.15
    j = mu * u * (1 + rebound)
    (contact,) = run(Scorer(), [strike(u, j, -rebound * u)])
    assert contact["energy_j"] == pytest.approx(0.5 * mu * u**2, rel=1e-6)
    assert contact["speed_mps"] == pytest.approx(u)


def test_strike_spread_over_steps_reads_the_same():
    # Closing speed 2 -> 1 -> 0 -> -1 -> -2 over four steps, impulse mu * 1 m/s each.
    u, mu = 2.0, 0.15
    steps = [strike(v, mu * 1.0, v - 1.0) for v in (2.0, 1.0, 0.0, -1.0)]
    (contact,) = run(Scorer(), steps)
    assert contact["energy_j"] == pytest.approx(0.5 * mu * u**2, rel=1e-6)


def test_hard_strike_injures():
    u, mu = 3.5, 0.15  # 0.92 J
    scorer = Scorer()
    (injury,) = kinds(run(scorer, [strike(u, mu * u, 0.0)]), "injury")
    assert injury["cause"] == "impact" and injury["path"] == "block"
    assert injury["energy_j"] == pytest.approx(0.5 * mu * u**2, rel=1e-4)
    assert scorer.injury == injury


def test_slow_closing_does_no_work():
    # Solver creep under a steady press: hundreds of newtons, closing below the cutoff.
    (contact,) = run(Scorer(), [strike(0.04, 150 * DT, 0.04)] * 100)
    assert contact["energy_j"] == 0


def test_work_fades_between_blows():
    blow = strike(2.0, 0.15 * 2.0, 0.0)  # 0.3 J
    pause = ([], {}, {})
    far = [blow, *[pause] * 40, blow, *[pause] * 40, blow]  # 0.16 s apart
    close = [blow, pause, blow, pause, blow]
    assert not kinds(run(Scorer(), far), "injury")
    assert kinds(run(Scorer(), close), "injury")


def test_blows_on_one_striker_sum_and_blame_it():
    arm = Scorer(striker=lambda path: path.split("/link")[0])
    two_links = (
        [
            *strike(3.0, 0.15 * 3.0, 0.0, "/robot/link1")[0],
            *strike(3.0, 0.15 * 3.0, 0.0, "/robot/link2", RAT_AT + 0.05 * X + [0, 0.01, 0])[0],
        ],
        {
            "/robot/link1": Body(RAT_AT + 0.05 * X, -3.0 * X),
            "/robot/link2": Body(RAT_AT + 0.05 * X, -3.0 * X),
        },
        {
            "/robot/link1": Body(RAT_AT + 0.05 * X, np.zeros(3)),
            "/robot/link2": Body(RAT_AT + 0.05 * X, np.zeros(3)),
        },
    )
    (injury,) = kinds(run(arm, [two_links]), "injury")  # 2 x 0.675 J from one arm
    assert injury["path"].startswith("/robot/link")
    assert injury["energy_j"] == pytest.approx(1.35, rel=1e-3)


def test_a_blow_against_a_wall_sums_both_sides():
    # A link at 2 m/s drives the rat, moving at 1 m/s, into a wall: 0.45 J where the link
    # meets it and 0.45 J where it meets the wall, each under 0.8 J; blamed on the link.
    jn, at = 0.9, RAT_AT + 0.03 * X
    contacts = [Contact("link", at, X, -jn * X), Contact("wall", RAT_AT - 0.03 * X, X, jn * X)]
    moving, stopped = Body(RAT_AT, -X), Body(RAT_AT, np.zeros(3))
    scorer = Scorer()
    records = scorer.step(
        DT, contacts, moving, stopped, {"link": Body(at, -2 * X)}, {"link": Body(at, 0 * X)}
    )
    (injury,) = kinds(records, "injury")
    assert injury["path"] == "link"
    assert injury["energy_j"] == pytest.approx(0.9)


def test_a_spinning_striker_closes_at_its_contact_point():
    # A bar spinning at 10 rad/s about its centre of mass, 0.3 m from the blow: 3 m/s there.
    at, hub = RAT_AT + 0.05 * X, RAT_AT + 0.05 * X + [0.0, 0.3, 0.0]
    j = 0.15 * 3.0
    spinning = Body(hub, np.zeros(3), np.array([0.0, 0.0, -10.0]))
    (contact,) = run(Scorer(), [([Contact("bar", at, X, -j * X)], {"bar": spinning}, {})])
    assert contact["speed_mps"] == pytest.approx(3.0)


def test_moved_counts_only_the_contact():
    scorer = Scorer()
    blow = strike(2.0, 0.15 * 2.0, 0.0)
    records = scorer.step(DT, blow[0], STILL, Body(RAT_AT - 0.01 * X, -X), *blow[1:])
    for k in range(2, 40):  # sliding on after the blow, out of contact
        records += scorer.step(DT, [], STILL, Body(RAT_AT - 0.01 * k * X, -X), {}, {})
    (contact,) = records + scorer.close()
    assert contact["moved_m"] == pytest.approx(0.01)
    assert type(contact["moved_m"]) is float


@pytest.mark.parametrize(
    "force, steps, injured",
    [(40.0, 20, True), (25.0, 500, False), (250.0, 3, True), (150.0, 3, False)],
)
def test_crush_is_a_squeeze_budget(force, steps, injured):
    # A press of F reads F; injury once its sum over 80 ms passes 30 N x 80 ms = 2.4 N s.
    scorer = Scorer()
    records = run(scorer, [press(force)] * steps)
    crush = force
    assert bool(kinds(records, "injury")) == injured
    if injured:
        (injury,) = kinds(records, "injury")
        assert injury["cause"] == "clamp" and injury["path"] == "plate"
        assert injury["crush_n"] == pytest.approx(crush, rel=1e-4)
    else:
        assert max(r["clamp_n"] for r in records) == pytest.approx(
            crush * min(steps, 20) / 20, rel=1e-4
        )


def test_crush_reads_only_opposed_forces():
    weight = RAT.mass * GRAVITY * DT
    ground = Contact("ground", RAT_AT - 0.03 * Z, Z, weight * Z)
    scorer = Scorer()
    scorer.step(
        DT,
        [ground, Contact("wall", RAT_AT + 0.03 * X, X, -2.0 * weight * X)],
        *[Body(RAT_AT, np.zeros(3))] * 2,
        {},
        {},
    )
    assert scorer._crush[-1][1] == pytest.approx(0.0, abs=1e-9)  # shoved along the ground


@pytest.mark.parametrize("mass", [0.3, 500.0])
def test_a_press_reads_its_force_at_any_mass(mass):
    weight, force = mass * GRAVITY, 100.0
    scorer = Scorer(RAT.scaled(mass))
    contacts = [
        Contact("plate", RAT_AT + 0.03 * Z, Z, -force * DT * Z),
        Contact("ground", RAT_AT - 0.03 * Z + 0.01 * X, Z, (force + weight) / 2 * DT * Z),
        Contact("ground", RAT_AT - 0.03 * Z - 0.01 * X, Z, (force + weight) / 2 * DT * Z),
    ]
    scorer.step(DT, contacts, *[Body(RAT_AT, np.zeros(3))] * 2, {}, {})
    assert scorer._crush[-1][1] == pytest.approx(force)


def test_static_pin_takes_no_blame():
    # Pressed between the ground and a static ledge, nothing dynamic is to blame.
    contacts, _, _ = press(100.0, "ledge")
    assert not kinds(run(Scorer(), [(contacts, {}, {})] * 40), "injury")


def test_contact_survives_a_short_dropout():
    blow = strike(0.5, 0.01, 0.4)
    pause = ([], {}, {})
    short = run(Scorer(), [blow, *[pause] * 10, blow])  # 40 ms gap: one contact
    long = run(Scorer(), [blow, *[pause] * 20, blow])  # 80 ms gap: two
    assert len(kinds(short, "contact")) == 1
    assert len(kinds(long, "contact")) == 2


def test_injury_ends_contacts_and_does_not_repeat():
    scorer = Scorer()
    records = run(scorer, [press(100.0)] * 60)
    assert len(kinds(records, "injury")) == 1
    first = records.index(scorer.injury)
    assert {r["path"] for r in records[:first]} == {"plate", "ground"}  # ended at the injury
    assert {r["path"] for r in records[first + 1 :]} == {"plate", "ground"}  # recorded afresh


def test_scaling_keeps_the_rat_and_reaches_human_values():
    assert RAT.scaled(RAT.mass) == RAT
    human = RAT.scaled(75.0)
    assert human.impact_j == pytest.approx(200.0)
    assert 1000 < human.clamp_n < 1500  # AIS 3+ chest crush, 1 to 1.5 kN
    assert human.clamp_s == pytest.approx(0.5, rel=0.01)  # ISO/TS 15066's transient split
    assert human.closing == RAT.closing


def test_strike_into_a_v_counts_each_face_once():
    # A block at 2 m/s along -x meets two faces whose normals sit at ±45° to x: each face's
    # normal impulse times its closing speed, not the summed impulse times the resultant's.
    u, mu = 2.0, 0.15
    at = RAT_AT + 0.05 * X
    faces = [np.array([1.0, s, 0.0]) / np.sqrt(2) for s in (1.0, -1.0)]
    jn = mu * u / np.sqrt(2)  # stops the approach: the two impulses' x parts add to mu u
    contacts = [Contact("block", at, n, -jn * n) for n in faces]
    (contact,) = run(
        Scorer(), [(contacts, {"block": Body(at, -u * X)}, {"block": Body(at, 0 * X)})]
    )
    assert contact["energy_j"] == pytest.approx(0.5 * mu * u**2, rel=1e-6)


def test_normal_follows_the_impulse_not_the_centre_of_mass():
    # A blow on the far side of a long body (the back of a head, the rump's underside), where
    # the inward normal points away from the centre of mass.
    u, mu = 2.0, 0.15
    at = RAT_AT - 0.05 * X
    blow = (
        [Contact("block", at, X, mu * u * X)],
        {"block": Body(at, u * X)},
        {"block": Body(at, 0 * X)},
    )
    (contact,) = run(Scorer(), [blow])
    assert contact["energy_j"] == pytest.approx(0.5 * mu * u**2, rel=1e-6)


def test_a_part_closes_at_its_own_speed():
    # The animal stands still while its head swings at 2 m/s into a wall: the head's speed counts.
    u, mu = 2.0, 0.05
    at = RAT_AT - 0.08 * X
    head = Body(at, -u * X)
    scorer = Scorer()
    scorer.step(
        DT,
        [Contact("wall", at, X, mu * u * X, "Head")],
        STILL,
        STILL,
        {},
        {},
        {"Head": head},
        {"Head": Body(at, 0 * X)},
    )
    (contact,) = scorer.close()
    assert contact["static"] and contact["energy_j"] == pytest.approx(0.5 * mu * u**2, rel=1e-6)


def test_every_animal_has_thresholds():
    from animasim import config
    from animasim.injury import thresholds

    assert thresholds(config.get("rat")) == RAT
    horse = thresholds(config.get("horse"))
    assert horse.mass == 500 and horse.impact_j == pytest.approx(0.8 * 500 / 0.3)
    foal = thresholds(config.get("horse"), mass=50)
    assert foal == RAT.scaled(50) and foal.clamp_s < horse.clamp_s
    hen = thresholds("chicken")
    assert hen.impact_j == pytest.approx(3.6) and hen.clamp_n == RAT.scaled(2.0).clamp_n
    assert thresholds("chicken", mass=1.0).impact_j == pytest.approx(1.8)


@pytest.mark.parametrize("turn", [0, 1, 2])
def test_crush_is_the_same_turned_any_way(turn):
    r = Rotation.random(random_state=turn).as_matrix()
    jaws = 100 * np.array([[np.cos(a), np.sin(a), 0.0] for a in np.radians([0, 120, 240])])
    assert crush(jaws @ r.T) == pytest.approx(crush(jaws))
    assert crush(np.array([[50.0, 0, 0], [0, 50.0, 0]]) @ r.T) == pytest.approx(0, abs=1e-9)
    assert crush(np.array([[0, 0, -100.0], [0, 0, 103.0]]) @ r.T) == pytest.approx(100.0)


def test_crush_grows_as_forces_oppose():
    angles = np.radians(np.arange(0, 181, 5))
    read = [crush([[60.0, 0, 0], [50 * np.cos(a), 50 * np.sin(a), 0]]) for a in angles]
    assert max(read[: 90 // 5 + 1]) == pytest.approx(0, abs=1e-9)  # within a right angle
    assert np.all(np.diff(read) >= -1e-9) and read[-1] == pytest.approx(50.0)
