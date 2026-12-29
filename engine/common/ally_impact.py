"""Companion operation clocks relative to summon, in seconds."""
from .impact import retained
from ..data import companion_rules as rules



# Friend operations have DelayMs=100. Self operations on the same skill
# may start immediately, so this offset belongs only to the player ledger.
from ..data.companion_rules import FRIEND_DELAY


# Active Friend skills with a timed stat or watched parent. OnStart
# passives are removed by OperationController.ClearAllAppliedOperation.
from ..data.companion_rules import TIMED_FRIEND


def scheduled(row, motion, summon):
    key = row["id"]
    pair = row["comp"], key
    if pair in TIMED_FRIEND:
        row = dict(row, timed_friend=TIMED_FRIEND[pair])
    if key in FRIEND_DELAY.get(row["comp"], ()):
        row = dict(row, friend_delay=.1)
    distance = rules.TRAVEL_MS_PER_M.get(pair)
    if pair == (rules.THROWER, "a2"):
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
            if release < getattr(motion, "split", 0) <= release + delay or not retained(motion, release, release+delay):
                continue
            impacts.append(t + delay / 1000)
        return dict(row, impacts=sorted(impacts),
                    activation_times=row.get("activation_times", row["impacts"]))
    fixed = rules.FIXED_DELAY_S.get(pair)
    if pair == rules.SINGLE_THROW:
        row = dict(row, atk=1)
    if fixed:
        return dict(row, impacts=[t + fixed for t in row["impacts"]])
    if row["comp"] == rules.THROWER:
        if key in ("special_b", "special_n"):
            # 809400. Four lines of 24000 or 8000 per thousand.
            return dict(row, pct=2400 if key == "special_b" else 800, impacts=[0.])
        if key in ("a3_n", "a3_b"):
            # 809440 creates the touch area after 1200 ms.
            return dict(row, impacts=[t + 1.2 for t in row["impacts"]])
    if row["comp"] == rules.COSMIC:
        if key in ("sum_atk_p", "sum_cd_p"):
            return dict(row, impacts=[.1])
        if key in ("a1_1", "a1_2") and motion:
            from .impact import cosmic_contact
            start = round(1000 * summon)
            contacts = (cosmic_contact(motion, start + round(t * 1000)) for t in row["impacts"])
            return dict(row, impacts=sorted((hit-start)/1000 for hit in contacts if hit is not None))
    return row


from ..data.companion_rules import EVENT_PROCS


def world_procs(timeline, choice, level, summon, duration, rows, proc):
    """Eligible World Boss attack events and expected arrivals for one passive."""
    from .passive import activations
    from .timeline import ally_rotation, ms, queued_time

    origin, end = ms(summon * 1000), ms(duration * 1000)
    motion = getattr(timeline, "motion", None)
    if choice == rules.COSMIC:
        # 816460 triggers on basic skill activation. Its child is queued
        # for 200 ms of animation time before 816411 reserves damage.
        speed = timeline.snapshot(origin)[0]
        tick_clock = getattr(timeline, "tick_clock", False)
        casts = ally_rotation(choice, level, round(speed, 6), end, tick_clock=tick_clock)
        queue = (queued_time(200, 0, lambda _: speed, tick_clock=True)
                 if tick_clock else ms(200 / (1 + speed / 100)))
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
            release = origin + at
            at += int(motion.distance(release) * delay / 1000)
            if not retained(motion, release, origin + at + fixed):
                continue
        at += fixed
        if at < end:
            yield at / 1000, mass
