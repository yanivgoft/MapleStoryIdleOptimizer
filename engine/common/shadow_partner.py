"""Shadow Partner deals one delayed skill hit on the triggering enemy."""
KEY = "SHADOW_PARTNER"


def add_partner(model, rows, rates, hit):
    # The timeline replaces these branch rates with actual contacts below.
    # Average mode has only target-blended attack rates. Undo the blend first.
    chance = model.DATA.SHADOW_PARTNER["chance"]
    boss = normal = 0.
    for source in model.DATA.PARTNER_SOURCES:
        if not rates.get(source):
            continue
        targets = model.row_targets[source]
        frequency = rates[source] / model.target_count_mult(targets)
        boss += frequency
        normal += frequency * model.fight.cap_targets(targets)
    model.partner_rates = (boss * chance, normal * chance)
    rows[KEY] = model.blended(model.branch_pair(KEY, *model.partner_rates, hit, 0., 0., 1))


def project_partner(model, samples, projected, marks, split, end, triggers, weight):
    """Direct samples carry damage weights, not roll counts. Mark and pocket
    rows instead carry a fraction of their target cap per activation.
    """
    spec = model.DATA.SHADOW_PARTNER
    p, delay = spec["chance"], spec["delay_ms"]
    boss, normal = [], []
    for source in model.DATA.PARTNER_SOURCES:
        if source not in model.row_targets:
            continue
        cap = model.fight.cap_targets(model.row_targets[source])
        if source in projected:
            b, n = projected[source][1]
        elif source == "MARK_OF_ASSASSIN":
            b, n = marks
        else:
            b = n = samples.get(source, ((), None))[0]
        fractional = source in projected or source == "MARK_OF_ASSASSIN"
        for at, mass in b:
            if max(split, spec["ready_ms"]) <= at and at + delay < end:
                boss.append((at + delay, p * (mass if fractional else 1.)))
        for at, mass in n:
            hit = at + delay
            if at < spec["ready_ms"] or hit >= (split or end):
                continue
            normal.append((hit, p * cap * (mass if fractional else 1.)))
            if triggers is not None:
                # The HP replay resolves each actual victim separately.
                triggers.append((at, source, p, None, hit, weight(hit) * (mass if fractional else 1.), None))
    boss.sort()
    normal.sort()
    return model.partner_rates, (boss, normal)
