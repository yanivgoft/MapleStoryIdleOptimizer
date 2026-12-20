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
    return row
