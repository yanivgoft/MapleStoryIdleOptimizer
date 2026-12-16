"""Replace averaged artifact terms on timed player hits only."""


class Candle:
    """9051700–9051770. Assume one wave and a shared parent expiry."""

    def __init__(self, model):
        from ..artifacts import sv

        star = model.art_effects.equipped["candle"]
        rows = model.art_effects.rows
        self.final = sv("candle_final_damage", star)
        self.boss = sv("candle_boss_damage", star)
        self.mean_final = rows["candle_final_damage"]
        self.mean_boss = rows["candle_boss_damage"]

    def boss_bucket(self, model, key):
        """Recover each row's additive boss bucket, including skill mastery."""
        if model.monster_type not in ("boss", "breakthrough") or key not in model.ledger.pairs:
            return None
        outside = model.extra_boss * model.timing_factors(key)[0]
        if key == "FROZEN_ORB":
            outside *= model.DATA.FROZEN_ORB_SINGLE_TARGET_FACTOR
        multiplier = model.ledger.pairs[key][3]
        return 100 * multiplier / outside if outside and multiplier else None

    def factor(self, at, bucket):
        result = (100 + (self.final if at < 40000 else 0)) / (100 + self.mean_final)
        if bucket:
            bonus = self.boss if 20000 <= at < 40000 else 0
            result *= (bucket - self.mean_boss + bonus) / bucket
        return result


def timer_factor(pre, at, active_attack):
    """9030100 and 9040200. Replace average Charm and Hexagon at impact."""
    stacks = min(3, at // 20000)
    factor = (100 + pre.hex_v * stacks) / (100 + pre.hex_avg)
    if pre.charm_val:
        attack = 100 + pre.a0 + active_attack
        bonus = pre.charm_val if at >= 10000 and at % 10000 < 5000 else 0
        factor *= (attack + bonus) / (attack + pre.charm_avg)
    return factor
