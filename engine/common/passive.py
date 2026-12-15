"""Expected successful activations on a discrete attack timeline."""
from collections import deque

from .impact import impact_time


def activations(attempts, cooldown):
    active = deque()
    blocked = 0.0
    for at, chance in attempts:  # chronological, including simultaneous rolls
        while active and active[0][0] <= at:
            blocked -= active.popleft()[1]
        # Successes inside one cooldown are mutually exclusive.
        success = chance * max(0, min(1, 1 - blocked))
        active.append((at + cooldown, success))
        blocked += success
        yield at, success


def meteor(model, actions, events, split, base, end, weight):
    data = model.DATA
    sources = ["BASIC_ATTACK", *data.TRIGGERS_METEOR]
    hits = sorted((impact_time(key, actions[key]["id"], event), key)
                  for key in sources if key in actions
                  for event in events[actions[key]["id"]])
    chance = data.METEOR_PROC_CHANCE / 100
    scales, counts = [], {}
    for branch in ("boss", "normal"):
        # Carry the same cooldown across the wave transition. Without a
        # transition the ledger evaluates two independent target scenarios.
        attempts = ((at, model.q_roll(chance, key, "normal" if at < split else branch))
                    for at, key in hits if at < end and (branch == "boss" or not split or at < split))
        rolls = activations(attempts, round(1000 * data.METEOR_PROC_ICD))
        samples = [(impact_time("METEOR_PROC", 54031, at), p)
                   for at, p in rolls if branch == "normal" or at >= split]
        # A proc targets the triggering creature. Do not transfer pending
        # wave damage to a newly spawned boss.
        cutoff = split if split and branch == "normal" else end
        samples = [(at, p) for at, p in samples if at < cutoff]
        counts[branch] = sum(p for _, p in samples)
        duration = base - split if branch == "boss" else (split or base)
        expected = model.meteor_proc_rate[branch] * duration / 1000
        scales.append(sum(p * weight(at) for at, p in samples) / expected if expected else 0)
    return (*scales, counts)
