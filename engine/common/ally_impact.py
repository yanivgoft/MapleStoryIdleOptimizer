"""Companion operation clocks relative to summon, in seconds."""


def scheduled(row, motion, summon):
    key = row["id"]
    if row["comp"] == "Night Lord":
        if key in ("special_b", "special_n"):
            # 809400. Four lines of 24000 or 8000 per thousand.
            return dict(row, pct=2400 if key == "special_b" else 800, impacts=[0.])
        if key == "a2":
            # 809430 has one damage operation and three trailing visuals.
            times = row["impacts"]
            if motion:
                times = [t + int(motion.distance(round(1000 * (summon + t))) * .130) / 1000 for t in times]
            return dict(row, impacts=times, atk=1)
        if key in ("a3_n", "a3_b"):
            # 809440 creates the touch area after 1200 ms.
            return dict(row, impacts=[t + 1.2 for t in row["impacts"]])
    if row["comp"] == "Dawn Warrior":
        if key in ("sum_atk_p", "sum_cd_p"):
            return dict(row, impacts=[.1])
        if key in ("a1_1", "a1_2") and motion:
            from .impact import cosmic_contact
            start = round(1000 * summon)
            return dict(row, impacts=[(cosmic_contact(motion, start + round(t * 1000)) - start) / 1000
                                     for t in row["impacts"]])
    return row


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
        # 806470 and 809480 are OnAttack. One attempt per damage event.
        attempts = sorted(ms(t * 1000) for row in rows
                          if row["kind"] == "basic" or (row["kind"] == "hit" and row["atk"])
                          for t in row.get("impacts", ()))
        delay = 150 if choice == "Bishop" else 0
    rolls = ((t, proc["chance"]) for t in attempts if t < end)
    for at, mass in activations(rolls, ms(proc["icd"] * 1000)):
        if motion and delay:
            at += int(motion.distance(origin + at) * delay / 1000)
        if at < end:
            yield at / 1000, mass
