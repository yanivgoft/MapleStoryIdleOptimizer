"""Companion operation clocks relative to summon, in seconds."""


# Friend operations have DelayMs=100. Self operations on the same skill
# may start immediately, so this offset belongs only to the player ledger.
FRIEND_DELAY = {
    "IL Mage": {"p3"}, "FP Mage": {"p1"}, "Bishop": {"p1", "p4_cd", "p4_as"},
    "Bow Master": {"p1"}, "Marksman": {"p1"}, "Night Lord": {"p2"},
    "Shadower": {"p1", "p2"}, "Corsair": {"p1", "p4"},
    "Wind Archer": {"whispers", "windwalk_cb"},
    "Blaze Wizard": {"p1_p", "p3_n", "p3_b", "p4_bt"},
    "Dawn Warrior": {"p2", "p3"},
}


# Active Friend skills with a timed stat or watched parent. OnStart
# passives are removed by OperationController.ClearAllAppliedOperation.
TIMED_FRIEND = {
    ("Bishop", "a1"): 806420, ("Bishop", "a2"): 806430,
    ("IL Mage", "a1"): 804420, ("Paladin", "a3"): 802440,
    ("Night Walker", "a2"): 813430, ("Night Walker", "a3"): 813440,
    ("Buccaneer", "a1_p"): 811420, ("Paladin", "p3"): 802470,
}


def scheduled(row, motion, summon):
    key = row["id"]
    pair = row["comp"], key
    if pair in TIMED_FRIEND:
        row = dict(row, timed_friend=TIMED_FRIEND[pair])
    if key in FRIEND_DELAY.get(row["comp"], ()):
        row = dict(row, friend_delay=.1)
    distance = {("Hero", "a2"): 80, ("Blaze Wizard", "basic"): 70,
                ("Night Walker", "basic"): 40, ("Night Walker", "a1_1"): 60, ("IL Mage", "basic"): 100,
                ("Bow Master", "a1"): 100, ("Bow Master", "a3"): 60,
                ("Marksman", "a1"): 100, ("Marksman", "basic"): 50, ("Marksman", "a3"): 50,
                ("Wind Archer", "vortex"): 70, ("Wind Archer", "song"): 60,
                ("Wind Archer", "pinpoint"): 70, ("Wind Archer", "pinpoint_second"): 70,
                ("Wind Archer", "pinpoint_debuff"): 70}.get(pair)
    if pair == ("Night Lord", "a2"):
        # 809430 has one damage operation and three trailing visuals.
        row = dict(row, atk=1)
        distance = 130
    # 814430 operation 2 and its child Weakness share the original target.
    queue = 600 if key in ("pinpoint_second", "pinpoint_debuff") else 0
    if distance and (motion or queue):
        impacts = []
        for t in row["impacts"]:
            release = round((summon + t) * 1000)
            delay = queue + (int(motion.distance(release) * distance / 1000) if motion else 0)
            if release < getattr(motion, "split", 0) <= release + delay:
                continue
            impacts.append(t + delay / 1000)
        return dict(row, impacts=sorted(impacts),
                    activation_times=row.get("activation_times", row["impacts"]))
    fixed = {("Dark Knight", "a3"): .9, ("Night Walker", "a1_2"): .4,
             ("Buccaneer", "p5"): .9, ("Buccaneer", "p5_mark"): .9,
             ("Corsair", "a2"): .5, ("Corsair", "a3"): 3.5, ("Corsair", "a3_dot"): 4.2, ("IL Mage", "a2"): .1, ("IL Mage", "a3_taken"): .5, ("Bow Master", "a2"): .5}.get(pair)
    if pair == ("Night Walker", "a1_2"):
        row = dict(row, atk=1)
    if fixed:
        return dict(row, impacts=[t + fixed for t in row["impacts"]])
    if row["comp"] == "Night Lord":
        if key in ("special_b", "special_n"):
            # 809400. Four lines of 24000 or 8000 per thousand.
            return dict(row, pct=2400 if key == "special_b" else 800, impacts=[0.])
        if key in ("a3_n", "a3_b"):
            # 809440 creates the touch area after 1200 ms.
            return dict(row, impacts=[t + 1.2 for t in row["impacts"]])
    if row["comp"] == "Dawn Warrior":
        if key in ("sum_atk_p", "sum_cd_p"):
            return dict(row, impacts=[.1])
        if key in ("a1_1", "a1_2") and motion:
            from .impact import cosmic_contact
            start = round(1000 * summon)
            return dict(row, impacts=sorted((cosmic_contact(motion, start + round(t * 1000)) - start) / 1000
                                     for t in row["impacts"]))
    return row


EVENT_PROCS = {"Bishop", "Night Lord", "Dawn Warrior", "Night Walker", "Wind Archer",
               "Buccaneer", "Paladin", "Dark Knight", "Blaze Wizard"}


def world_procs(timeline, choice, level, summon, duration, rows, proc):
    """Eligible World Boss attack events and expected arrivals for one passive."""
    from .passive import activations
    from .timeline import ally_rotation, ms

    origin, end = ms(summon * 1000), ms(duration * 1000)
    motion = getattr(timeline, "motion", None)
    if choice == "Dawn Warrior":
        # 816460 triggers on basic skill activation. Its child is queued
        # for 200 ms of animation time before 816411 reserves damage.
        speed = timeline.snapshot(origin)[0]
        casts = ally_rotation(choice, level, round(speed, 6), end)
        queue = ms(200 / (1 + speed / 100))
        attempts = [c.start + queue for c in casts if c.basic]
        delay = 80
    else:
        # OnAttack is once per operation. The damage gate excludes Dot.
        attempts = []
        for row in rows:
            if row["kind"] == "basic":
                pass
            elif (proc.get("trig") == "basic" or row["kind"] != "hit"
                  or not row["atk"] or row.get("g_br") == "nonboss"):
                continue
            attempts.extend(ms(t * 1000) for t in row.get("impacts", ()))
        attempts.sort()
        delay = {"Bishop": 150, "Wind Archer": 150}.get(choice, 0)
    fixed = {("Dark Knight", "p4"): 600, ("Paladin", "p4"): 500,
             ("Buccaneer", "p4"): 500}.get((choice, proc.get("id")), 0)
    boost = next((r for r in rows if r.get("id") == proc.get("boost_src", "-")), None)

    def chance(at):
        if boost and any(t <= at / 1000 < t + boost["dur"] for t in boost["impacts"]):
            return proc["boost_chance"]
        return proc["chance"]

    rolls = ((t, chance(t)) for t in attempts if t < end)
    for at, mass in activations(rolls, ms(proc["icd"] * 1000)):
        if motion and delay:
            at += int(motion.distance(origin + at) * delay / 1000)
        at += fixed
        if at < end:
            yield at / 1000, mass
