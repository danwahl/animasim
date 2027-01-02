"""The chicken's clips, authored on its own skeleton from its rest pose. Lengths in metres."""

import math

from mathutils import Matrix, Vector
from pose import Pose, Rig, ease, keyed, turn

HIP = Vector((0, 0.040, 0.222))
NECK = ("Neck1", "Neck2", "Neck3", "Head")
BEAK = Vector((0, -0.194, 0.357))  # its tip
LEAN = 23.0  # degrees the metatarsus leans back from vertical, standing
TOE = 0.070  # the middle toe, from its joint to where its tip bears

# Gaits: a stride is two steps. The body's speed is stride / seconds. The walk is a hen's at
# 0.5 m/s: stride frequency 2.01 U^0.53 Hz, length 0.49 U^0.44 m and duty factor 0.79 - 0.15 U
# (Rose et al. 2016, PMC4828670). The run's stride carries its fit past the 0.83 m/s
# it was made to; its duty factor, under the fit's 0.53, is set for a moment in the air.
WALK = {"stride": 0.36, "seconds": 22 / 30, "duty": 0.71, "lift": 0.040, "fold": 30,
        "sink": 0.010}
RUN = {"stride": 0.64, "seconds": 11 / 30, "duty": 0.48, "lift": 0.050, "fold": 100,
       "sink": 0.018}
# ``fold`` tips the metatarsus forward in mid-swing, which keeps the knee down off the back.
# The metatarsus's lean at touchdown and toe-off (Grossi et al. 2014, PMC3915051): the foot
# lands ahead of the ankle, and the ankle passes over it.
LAND, LEAVE = 48.0, -18.0
# Of each step, the part for which the head stays still over the ground while the body passes
# under it; then it is thrust forward, from about double support, over 0.15 s (pigeons take 0.10
# to 0.15 s; no figure for chickens was found).
HEAD_HOLD = 0.6


def wave(t, period, phase=0.0):
    return math.sin(2 * math.pi * (t / period - phase))


def pulse(t, start, length):
    """0 to 1 and back over [start, start + length]."""
    x = (t - start) / length
    return math.sin(math.pi * x) ** 2 if 0 < x < 1 else 0.0


def body(p, up=0.0, along=0.0, sway=0.0, **angles):
    p.move("Body", by=(sway, along, up), about=HIP, **angles)


def head(p, dy=0.0, dz=0.0, dx=0.0, **angles):
    """Put the head at an offset from where it stands, level unless turned."""
    head_at(p, p.rig.base["Head"].translation + Vector((dx, dy, dz)), **angles)


def beak_at(p, point, k=1.0, **angles):
    """Bring the tip of the beak to a point, or ``k`` of the way there from standing."""
    stand = p.rig.base["Head"].translation
    angles = {name: a * k for name, a in angles.items()}
    at = stand.lerp(Vector(point) - turn(**angles).to_3x3() @ (BEAK - stand), k)
    at.y -= 0.12 * k * (1 - k)  # out in front of the breast on the way
    head_at(p, at, **angles)


def head_at(p, target, **angles):
    """Put the head at a point, the neck curving to it and stretching as it must: a neck's S
    straightens under its feathers."""
    p.arch(NECK[:-1], "Head", Vector(target), **angles)


def leg(p, side, dy=0.0, dz=0.0, dx=0.0, lean=LEAN, toes=0.0):
    """Put a foot at an offset from where it stands, the metatarsus leaning back from vertical by
    ``lean`` and the toes pitched, and bend the leg to it."""
    s, base = (1 if side == "L" else -1), p.rig.base
    foot, ankle = base[f"Toes.{side}"].translation, base[f"Metatarsus.{side}"].translation
    at = foot + Vector((s * dx, dy, dz))
    a = math.radians(lean)
    to = at + Vector((0, math.sin(a), math.cos(a))) * (ankle - foot).length
    short = p.two_bone(f"Femur.{side}", f"Tibia.{side}", ankle, to, (0, -1, 0))
    p.rig.missed(f"{side} leg", short)
    toe_end = p.matrix(f"Tibia.{side}") @ base[f"Tibia.{side}"].inverted() @ ankle - to
    at = at + toe_end  # out of reach, the foot comes up with the leg
    m = p.matrix(f"Metatarsus.{side}") @ base[f"Metatarsus.{side}"].inverted()
    p.aim(f"Metatarsus.{side}", m @ foot, at)
    p.place(f"Toes.{side}", at, pitch=toes)
    # As the foot rolls off its front toes, the hind one hangs.
    p.place(f"HindToe.{side}", p.head(f"HindToe.{side}"), pitch=-0.3 * toes)


def wing(p, side, spread=0.0, beat=0.0, lag=0.0, fold=0.0):
    """Open a wing by ``spread`` (0 folded on the flank, 1 held level), raised by ``beat``
    degrees, its outer half by ``lag`` more. ``fold`` draws the hand back in."""
    s, out = (1 if side == "L" else -1), spread * (1 - fold)
    p.move(f"Wing3.{side}", pitch=58 * out)
    p.move(f"Wing2.{side}", by=(0, 0, -0.020 * out), pitch=30 * out)
    p.move(f"Wing3.{side}", roll=-s * 0.5 * lag)
    p.move(f"Wing2.{side}", roll=-s * lag)
    p.move(f"Wing1.{side}", roll=-s * (90 * spread + beat))


def wings(p, *args, **kwargs):
    for side in "LR":
        wing(p, side, *args, **kwargs)


def stand(p, breath=0.0, **shift):
    body(p, up=0.001 * breath, **shift)
    for side in "LR":
        leg(p, side)


# --- gaits --------------------------------------------------------------------------


def step(gait, u):
    """A foot at phase u of its stride, from touchdown: how far back and up it is, its
    metatarsus's lean and its toes' pitch. Late in stance the foot rolls over its toe tips."""
    duty, travel = gait["duty"], gait["stride"] * gait["duty"]

    def roll(phi):
        r = math.radians(phi)
        return TOE * (math.cos(r) - 1), TOE * math.sin(r)

    off = 52.0  # toe pitch as the foot leaves the ground
    if u < duty:
        w = u / duty
        phi = off * ease((w - 0.62) / 0.38)
        back, up = roll(phi)
        return travel * (w - 0.5) + back, up, LAND + (LEAVE - LAND) * w, -phi
    w = (u - duty) / (1 - duty)
    back, up = roll(off)
    y0, y1 = travel / 2 + back, -travel / 2
    # The toes hang as the foot folds up, then lift to land flat.
    curl = -off * (1 - ease(w / 0.9)) - 28 * math.sin(math.pi * w) ** 2 * (1 - w)
    lean = LEAVE + (LAND - LEAVE) * ease(w) - gait["fold"] * math.sin(math.pi * w) ** 2 * (1 - w)
    rise = up * (1 - w) ** 2 + gait["lift"] * math.sin(math.pi * w) ** 1.3
    return y0 + (y1 - y0) * ease(w), rise, lean, curl


def locomote(rig, name, gait, pitch, bob, strides, spread=0.0):
    period = gait["seconds"]
    speed = gait["stride"] / period

    def frame(t):
        p = Pose(rig)
        s = t / period
        double = 2 * math.pi * 2 * s  # twice a stride
        # The body is lowest in the middle of a running step and highest in a walking one.
        rise = math.cos(double - 2 * math.pi * 2 * gait["duty"] / 2)
        rise *= 0.004 if gait["duty"] > 0.5 else -0.007
        sway = math.cos(2 * math.pi * (s - gait["duty"] / 2))  # over the left foot at mid-stance
        body(p, up=-gait["sink"] + rise, sway=0.010 * sway, pitch=pitch, roll=2.5 * sway,
             yaw=-3 * wave(s, 1.0, gait["duty"] / 2 - 0.25))
        p.move("Tail", pitch=2.0 * math.cos(double))
        for side, phase in (("L", 0.0), ("R", 0.5)):
            dy, dz, lean, toes = step(gait, (s - phase) % 1.0)
            leg(p, side, dy, dz, dx=-0.014, lean=lean, toes=toes)
        if bob:
            # Two bobs a stride. Over the hold the head drifts back at the body's speed, so it is
            # still over the ground; the thrust brings it forward again as the foot lands.
            u, stay = (2 * s + HEAD_HOLD) % 1.0, HEAD_HOLD
            reach = speed * stay * period / 2
            dy = reach * (u / stay - 0.5) if u < stay else reach * (
                0.5 - ease((u - stay) / (1 - stay)))
            head(p, dy=dy - 0.012, dz=-0.004)
        else:
            head(p, dy=-0.045, dz=-0.045, pitch=2)
        if spread:
            wings(p, spread, 3 + 3 * math.cos(double))
        return p

    rig.write(name, period * strides, frame)
    print(f"NOTE {name}: {speed:.2f} m/s, {1 / period:.2f} strides/s")


# --- standing -----------------------------------------------------------------------


def look(t, turns):
    """A bird's gaze: still, then a quick turn of the head. ``turns`` is [(time, angles)]."""
    return keyed(t, [k for when, a in turns for k in ((max(when - 0.1, 0.0), {}), (when, a))])


def idle(rig):
    turns = [(0.0, {"yaw": 0, "roll": 0}), (0.7, {"yaw": 32}), (1.5, {"yaw": 24, "roll": 12}),
             (2.1, {"yaw": -26, "roll": 0}), (3.1, {"yaw": -38, "roll": -8}),
             (3.8, {"yaw": 0, "roll": 0}), (4.0, {})]

    def frame(t):
        p = Pose(rig)
        # Her weight goes over to one foot, then the other; the head keeps still.
        over = ease((t - 0.3) / 0.9) - 2 * ease((t - 1.7) / 1.0) + ease((t - 3.1) / 0.8)
        stand(p, wave(t, 2.0), sway=0.0055 * over, roll=-over)
        head(p, dz=0.001 * wave(t, 2.0), **look(t, turns))
        return p

    rig.write("Idle", 4.0, frame)


def alert(rig):
    """Neck up, body raised, looking about sharply."""
    turns = [(0.0, {"yaw": 0, "pitch": 0}), (0.4, {"yaw": 45}), (1.1, {"yaw": -40}),
             (1.6, {"yaw": -58, "pitch": 6}), (2.3, {"yaw": 20, "pitch": 0}), (2.9, {"yaw": 0}),
             (3.0, {})]

    def frame(t):
        p = Pose(rig)
        over = ease((t - 0.2) / 0.8) * ease((2.8 - t) / 0.8)
        body(p, up=0.006, sway=-0.007 * over, pitch=10, roll=over)
        for side in "LR":
            leg(p, side)
        head(p, dy=0.012, dz=0.034, **look(t, turns))
        return p

    rig.write("Idle_2", 3.0, frame)


def stoop(p, k, yaw=0.0):
    """Tip the body down by k (0 to 1) so the beak can reach the ground."""
    body(p, up=-0.030 * k, pitch=-24 * k, yaw=yaw * k)


def eating(rig):
    """Head down, a run of pecks, up to swallow, and again."""
    pecks = (0.62, 0.92, 1.22, 2.10, 2.40, 2.70)

    def frame(t):
        p = Pose(rig)
        k = ease(t / 0.4) * ease((3.4 - t) / 0.45)
        swallow = ease((t - 1.35) / 0.2) * ease((1.95 - t) / 0.25)
        stoop(p, k * (1 - 0.5 * swallow), yaw=5 * math.sin(2 * t))
        for side in "LR":
            leg(p, side)
        strike = sum(pulse(t, x - 0.10, 0.20) for x in pecks)
        at = (0.018 * math.sin(3.1 * t), -0.185, 0.046 - 0.045 * strike)
        beak_at(p, at, k * (1 - 0.6 * swallow), pitch=-62)
        return p

    rig.write("Eating", 3.6, frame)


def scratch(rig):
    """Forage: rake the ground back with one foot, the other, the first again, then peck at what
    turned up."""
    rakes = (("L", 0.35), ("R", 0.75), ("L", 1.15))
    rake = [(0.0, {"lean": LEAN}), (0.10, {"y": -0.055, "z": 0.045, "lean": 45, "toes": 0}),
            (0.1667, {"y": -0.050, "z": 0.0, "lean": 40}),
            (0.30, {"y": 0.075, "z": TOE * math.sin(math.radians(28)), "lean": 20, "toes": -28}),
            (0.35, {"z": 0.050}), (0.40, {"y": 0.0, "z": 0.0, "lean": LEAN, "toes": 0})]

    def frame(t):
        p = Pose(rig)
        k = ease(t / 0.3) * ease((3.2 - t) / 0.4)
        low = ease((t - 1.65) / 0.3) * ease((3.0 - t) / 0.4)
        over = sum((-1 if side == "L" else 1) * pulse(t, start - 0.06, 0.5)
                   for side, start in rakes)
        tilt = 0.45 * k + 0.55 * low
        body(p, up=-0.030 * tilt, sway=0.024 * over, pitch=-24 * tilt, roll=3 * over)
        for side in "LR":
            f = {"y": 0.0, "z": 0.0, "lean": LEAN, "toes": 0.0}
            for which, start in rakes:
                if which == side and start <= t <= start + 0.4:
                    f = {**f, **keyed(t - start, rake)}
            leg(p, side, f["y"], f["z"], lean=f["lean"], toes=f["toes"])
        strike = sum(pulse(t, x - 0.10, 0.20) for x in (2.1, 2.42))
        # Watching the ground, then at it, close in where the feet have raked.
        beak_at(p, (0, -0.212 + 0.052 * low, 0.262 - 0.216 * low - 0.045 * strike), k,
                pitch=-34 - 31 * low)
        return p

    rig.write("Scratch", 3.4, frame)


def preen(rig):
    """The head turned back over the left wing, drawing the beak along its feathers."""
    near = [v.co for v in rig.mesh.data.vertices if v.co.x > 0]

    def on_wing(y, z):
        return Vector((max(c.x for c in near if abs(c.y - y) < 0.012 and abs(c.z - z) < 0.012),
                       y, z))

    strokes = [on_wing(y, 0.272) for y in (-0.005, 0.045)]

    def frame(t):
        p = Pose(rig)
        k = ease(t / 0.5) * ease((3.6 - t) / 0.5)
        body(p, up=-0.004 * k, yaw=-6 * k, roll=4 * k)
        for side in "LR":
            leg(p, side)
        wing(p, "L", beat=7 * k)
        # Three strokes: along the feather, nibbling, and back to its root.
        u = (min(max((t - 0.5) / 2.6, 0), 1) * 3) % 1.0
        along = ease(u / 0.75) if u < 0.75 else 1 - ease((u - 0.75) / 0.25)
        held = p.matrix("Wing1.L") @ rig.base["Wing1.L"].inverted()
        at = held @ strokes[0].lerp(strokes[1], along)
        at.x += 0.0015 * (1 + wave(t, 2 / 15)) * k
        beak_at(p, at, k, yaw=138, pitch=-42)
        return p

    rig.write("Preen", 3.6, frame)


def flap(rig):
    """Stretch up and beat the wings a few times, standing."""
    beats, start, end = 9, 0.3, 1.5  # 7.5 a second: four frames each, so both ends are shown

    def frame(t):
        p = Pose(rig)
        k = ease(t / 0.3) * ease((1.9 - t) / 0.4)
        up = ease(t / 0.35) * ease((2.0 - t) / 0.4)
        beat, lag, fold = beating((t - start) / (end - start) * beats, beats)
        body(p, up=0.012 * up, along=-0.006 * up, pitch=24 * up)
        for side in "LR":
            leg(p, side)
        wings(p, k, beat * k, lag * k, fold=fold)
        head(p, dy=0.020 * up, dz=0.040 * up, pitch=6 * up)
        return p

    rig.write("Flap", 2.0, frame)


def beating(x, beats):
    """A wing's (beat, lag, fold) x beats into a bout of them, from the top: down spread and up
    half folded, over 120 degrees. It starts and ends held at the top."""
    on = ease(2 * x) * ease(2 * (beats - x))
    a = 2 * math.pi * min(max(x, 0), beats)
    return 12 + 60 * math.cos(a), -18 * math.sin(a) * on, 0.25 * (1 - math.sin(a)) * on


def startle(rig):
    """Jump up off both feet with the wings beating, and land in a crouch."""
    off, peak, rise, high, pull = 0.20, 0.40, 0.055, 0.200, 7.3  # the wings bear a quarter
    down = peak + math.sqrt(2 * (high - 0.02) / pull)  # when the feet land, the body at 0.02
    keys = [(0.0, {"lean": LEAN}), (0.10, {"pitch": -6}),
            (off, {"pitch": 18, "lean": -5, "toes": -40, "tuck": TOE * math.sin(0.698) - rise}),
            (peak, {"lean": 25, "toes": -45, "tuck": 0.0}),
            (down, {"pitch": 6, "toes": 0, "lean": LEAN, "tuck": -0.02}),
            (down + 0.10, {"pitch": -4}), (1.1, {"pitch": 0})]

    def hop(t, t0, t1, a, b, va=0.0, vb=0.0):
        """From a to b, leaving and arriving at speeds va and vb."""
        x, d = (t - t0) / (t1 - t0), t1 - t0
        return (a * (1 + 2 * x) * (1 - x) ** 2 + va * d * x * (1 - x) ** 2
                + b * x * x * (3 - 2 * x) - vb * d * x * x * (1 - x))

    def height(t):
        if t < 0.10:
            return -0.060 * ease(t / 0.10)
        if t < off:
            return hop(t, 0.10, off, -0.060, rise, vb=pull * (peak - off))
        if t < down:
            return high - pull * (t - peak) ** 2 / 2
        if t < down + 0.08:
            return hop(t, down, down + 0.08, 0.02, -0.050, va=-pull * (down - peak))
        return -0.050 * (1 - ease((t - down - 0.08) / 0.35))

    def frame(t):
        p = Pose(rig)
        up, g = height(t), keyed(t, keys)
        get = g.get
        flying = off < t < down
        k = ease((t - 0.04) / 0.12) * ease((0.98 - t) / 0.25)
        body(p, up=up, pitch=get("pitch", 0))
        foot = max(up + get("tuck", 0), 0) if flying else (
            TOE * math.sin(math.radians(-get("toes", 0))))
        for side in "LR":
            leg(p, side, dz=foot, lean=g["lean"], toes=get("toes", 0))
        beat, lag, fold = beating((t - 0.1) * 7.5, 5)
        wings(p, k, beat * k, lag * k, fold=fold)
        head(p, dy=-0.010 * k, dz=up + 0.022 * k)
        return p

    rig.write("Jump", 1.1, frame)


def attack(rig):
    """A defensive peck: draw the head up and back, strike forward at chest height, recover."""
    keys = [(0.0, {}), (0.28, {"y": 0.030, "z": 0.026, "pitch": 12, "up": 0.004}),
            (0.40, {"y": -0.125, "z": -0.075, "pitch": -20, "along": -0.022, "wing": 0.25}),
            (0.43, {}), (0.60, {"y": 0.010, "z": 0.020, "pitch": 8, "along": 0.0, "wing": 0.0}),
            (1.0, {"y": 0.0, "z": 0.0, "pitch": 0, "up": 0.0})]

    def frame(t):
        p = Pose(rig)
        g = keyed(t, keys).get
        body(p, up=g("up", 0), along=g("along", 0), pitch=g("pitch", 0))
        for side in "LR":
            leg(p, side)
        wings(p, g("wing", 0), 10 * g("wing", 0))
        head(p, dy=g("y", 0), dz=g("z", 0), pitch=g("pitch", 0) * 0.5)
        return p

    rig.write("Attack", 1.0, frame)


def sit(rig):
    """Settled on the ground as on a nest or perch, the neck drawn in."""

    def frame(t):
        p = Pose(rig)
        body(p, up=-0.1275 + 0.0012 * wave(t, 2.0), along=0.0)
        p.move("Tail", pitch=10)
        for side in "LR":
            leg(p, side, dy=-0.042, dx=-0.024, lean=86)
        head(p, dy=0.010, dz=-0.138, **look(t, [(0.0, {"yaw": 0}), (1.2, {"yaw": 22}),
                                               (2.6, {"yaw": -8}), (3.6, {"yaw": 0}), (4.0, {})]))
        return p

    rig.write("Sit", 4.0, frame)


def death(rig):
    """Collapse onto the left side, a last beat of the wings, and lie still."""

    def limp(p, fall):
        """The legs hanging from the fallen body."""
        for side, stretch in (("L", 26), ("R", 10)):
            p.move(f"Femur.{side}", pitch=-10 * fall)
            p.move(f"Metatarsus.{side}", pitch=stretch * fall)
            p.move(f"Toes.{side}", pitch=-46 * fall)

    def clear(p, side):
        """Fold a leg up until its foot, held as it is, is out of the ground."""
        low = p.lowest(f"Metatarsus.{side}", f"Toes.{side}", f"HindToe.{side}")
        if low < 0:
            foot = Matrix.Translation((0, 0, -low)) @ p.matrix(f"Metatarsus.{side}")
            p.two_bone(f"Femur.{side}", f"Tibia.{side}",
                       rig.base[f"Metatarsus.{side}"].translation, foot.translation, (0, -1, 0))
            foot.translation = p.head(f"Metatarsus.{side}")
            p.turn_to(f"Metatarsus.{side}", foot)

    def frame(t):
        fall = ease(t / 0.55) ** 1.5
        flutter = pulse(t, 0.15, 0.7)

        def down(legs):
            p = Pose(rig)
            body(p, up=-0.138 * fall, sway=0.045 * fall, roll=84 * fall)
            low = p.lowest("Body", "Wing1.L", "Wing2.L", "Wing3.L")
            if low < 0:  # lying on the wing, not in the ground
                p.move("Body", by=(0, 0, -low))
            legs(p)
            return p

        # The feet stay planted as the legs give way, and slip out once the body is down.
        slack = ease((t - 0.20) / 0.35)
        p = down(lambda p: limp(p, fall))
        if slack < 1:
            p.mix(down(lambda p: [leg(p, side) for side in "LR"]), 1 - slack,
                  [f"{b}.{side}" for side in "LR"
                   for b in ("Femur", "Tibia", "Metatarsus", "Toes", "HindToe")])
        for side in "LR":
            clear(p, side)
        wing(p, "R", 0.32 * flutter, 30 * flutter * wave(t, 0.17))
        # The neck goes limp a little after the body, and the head comes to rest on its side.
        drop = ease((t - 0.1) / 0.75)
        root = p.head("Neck1")
        rest = Vector((root.x + 0.012, root.y - 0.112, 0.024))
        head_at(p, (rig.base["Head"].translation).lerp(rest, drop), roll=84 * drop,
                pitch=-8 * drop)
        return p

    rig.write("Death", 1.6, frame)


def write_clips(armature, mesh):
    rig = Rig(armature, mesh)
    locomote(rig, "Walk", WALK, pitch=0, bob=True, strides=1)
    locomote(rig, "Run", RUN, pitch=-6, bob=False, strides=1, spread=0.10)
    for clip in (idle, alert, eating, scratch, preen, flap, startle, attack, sit, death):
        clip(rig)
