"""Offline comparisons for recorded runs. No web inputs or fitted multipliers."""
from collections import Counter
from importlib import import_module

from . import CLASSES
from . import sensitivity


def world_ranking(job, preset, level, independent=False):
    """Compare the app table to full builds, separating attribution from rank."""
    if job not in CLASSES or preset.get("content_type") != "World Boss" or level < 1:
        raise ValueError("Use a World Boss preset and a positive companion level")
    module = import_module("engine.classes." + job)
    inputs = dict(module.defaults("World Boss"), **preset)
    inputs.pop("companion_levels", None)
    inputs.update(companion_level=level, _no_sweet_spot=True)
    if independent:
        for key in ("timeline_hold", "timeline_summon", "timeline_potion"):
            inputs.pop(key, None)
    base = sensitivity._Base(inputs, class_module=module)
    if not base.model.content.timeline:
        raise ValueError("Timeline required")
    table = sensitivity.companion_table(base, level)
    plan = inputs if independent else base.inputs
    def run(name):
        return module.model(dict(plan, companion_choice=name, companion_level=0 if name == "None" else level))
    neutral = run("None").total_dps
    rows = []
    for entry in table["rows"]:
        name = entry["name"]
        model = run(name)
        cr = model.companion_result
        own = cr["own_boss_dps"]
        rows.append(dict(name=name, table_rank=entry["rank_position"],
                         gain_pct=100*(model.total_dps/neutral-1),
                         own_pct=100*own/neutral,
                         support_pct=100*(model.companion_dps-own)/neutral,
                         rotation_pct=100*(model.player_dps/neutral-1),
                         summon_s=cr["s"], total_dps=model.total_dps))
    rows.sort(key=lambda row: -row["total_dps"])
    return rows
