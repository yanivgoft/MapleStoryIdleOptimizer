"""Regenerate growth and unlock references from a decoded rows directory.

Run python3 data/porting/skill_progression.py ROWS [--check].
Blank requirements are unspecified. Eligibility does not imply ownership.
"""
import argparse
import csv
import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GRAPHS = (1, 2, 3, 4, 5, 6, 7, 9, 20)


def growth(rows):
    by_level = {row["Level"]: row["Factor"] for row in rows}
    lines = ['"""Nonlinear growth factors for levels 301 through 1000, indexed by graph number."""',
             '# Generated from SkillLevelFactor by data/porting/skill_progression.py.', '', 'EXTENDED = {']
    for graph in GRAPHS:
        lines.append(f'    {graph}: (')
        for first in range(301, 1001, 8):
            values = [str(int(by_level[level][graph])) for level in range(first, min(first + 8, 1001))]
            lines.append('        ' + ', '.join(values) + ',')
        lines.append('    ),')
    return '\n'.join(lines + ['}', ''])


def unlocks(load):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow('creature source skill type level job_step parent mastery prerequisite tier'.split())
    seen = set()
    for source in ('HeroSkill', 'HeroSkillMastery'):
        for row in load(source):
            job = row['CreatureIndex']
            if not 1 <= job <= 16:
                continue
            skill = row.get('SkillIndex')
            mastery = row.get('MasteryIndex')
            key = job, source, mastery if mastery is not None else skill
            if key in seen:
                raise ValueError(f'Duplicate key {key}')
            seen.add(key)
            writer.writerow([job, source, skill, row.get('HeroSkillType'),
                             row.get('RequireCreatureLevel', row.get('RequireLevel')), row.get('JobStep'),
                             row.get('ParentSkillIndex'), mastery, row.get('RequireMasteryIndex'), row.get('TierIndex')])
    return out.getvalue()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rows', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()

    def load(name):
        return json.loads((args.rows / name).read_text())

    outputs = {'engine/data/extended_factors.py': growth(load('SkillLevelFactor')),
               'data/skill-unlocks.csv': unlocks(load)}
    for name, text in outputs.items():
        if args.check:
            if (ROOT / name).read_text() != text:
                raise SystemExit(f'Stale generated file: {name}')
        else:
            (ROOT / name).write_text(text)
