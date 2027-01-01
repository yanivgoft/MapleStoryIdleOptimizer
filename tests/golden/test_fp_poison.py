import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.common.poison import distribution, Poison
from engine.classes import fp_mage


class PoisonTests(unittest.TestCase):
    def test_ignite_does_not_require_elemental_drain(self):
        from engine.classes import fp_mage as job
        for level in (40, 49, 50):
            m = job._Model(dict(job.defaults("Chapter Boss"), level=level,
                                timeline_mode="Timeline", timeline_hold=(), _no_sweet_spot=True))
            self.assertEqual(hasattr(m, "drain_rate"), level >= 50)
            self.assertGreater(m.event_info["expected_procs"]["IGNITE"]["boss"], 0)

    def test_refresh_seed_and_expiry(self):
        stacks, damage = distribution(((0, False), (500, True), (700, False), (20700, None)), 21000)
        self.assertEqual(stacks[0][:2], (.5, .5))
        self.assertEqual(stacks[1], (0, .5, 0, .5, 0, 0))
        self.assertEqual(stacks[2], (0, .25, .25, .25, .25, 0))
        self.assertEqual(stacks[3][0], 1)
        self.assertEqual(dict(damage)[1000, 2, False], .25)
        self.assertEqual(dict(damage)[1500, 3, True], .25)

    def test_fire_requires_poison_and_an_active_region(self):
        from engine.common.poison import toxin_attempts
        hits = list(toxin_attempts([(100, False)], [100, 200, 300, 2200, 15000], [0]))
        self.assertEqual(hits, [(200, .5), (2200, .5)])
        self.assertEqual(list(toxin_attempts([], [1000], [0])), [])
        self.assertEqual(list(toxin_attempts([(2000, True)], [2100], [0])), [(2100, 1.)])

    def test_random_fire_shares_the_target_lock(self):
        from engine.common.poison import toxin_attempts
        from engine.common.persistent import wall_ticks
        from collections import defaultdict
        arrivals = defaultdict(list)
        wall_ticks([(0, .5)], 2000, arrivals)
        arrivals[1000].append(.3)
        hits = dict(toxin_attempts([(0, True)], [1100, 3000], [0], arrivals))
        self.assertAlmostEqual(hits[1000], .65)
        self.assertAlmostEqual(hits[1100], .35)
        self.assertAlmostEqual(hits[3000], .65)
        self.assertEqual(dict(toxin_attempts([(0, True)], [1000], [0], arrivals)), {1000: 1.})

    def test_overlapping_toxin_locks_survive_refresh_and_expiry(self):
        from engine.common.poison import toxin_attempts
        # Half lock at 19000, half at 19500. Only refreshed poison
        # survives 20000. Each cohort becomes eligible at its own edge.
        hits = list(toxin_attempts([(0, True), (19700, False)],
                                   [19500, 19999, 20000, 21000, 21500], [18000],
                                   {19000: [.5], 19500: [.5]}))
        self.assertEqual(hits, [(19000, .5), (19500, .5), (21000, .25), (21500, .25)])

    def test_simultaneous_refreshes_merge_locked_branches(self):
        from engine.common.poison import toxin_attempts
        # With a lock in progress, both rolls at 19.5s can create the
        # same expiry. Only the quarter failing both expires at 20s.
        phase = [(0, True), (19500, False), (19500, False), (19500, True)]
        self.assertEqual(list(toxin_attempts(phase, [19000, 21000], [18000])),
                         [(19000, 1.), (21000, .75)])

    def test_refreshes_keep_the_original_tick_phase(self):
        stacks, damage = distribution(((0, True), (250, False), (250, False),
                                       (500, None), (999, True), (1000, False)), 1001)
        self.assertEqual(stacks[4], (0, 0, 0, .25, .5, .25))
        self.assertEqual(dict(damage), {(1000, 3, True): .25, (1000, 4, False): .5,
                                        (1000, 5, False): .25})

    def test_toxin_cache_ignores_ineligible_contacts(self):
        from engine.common.poison import toxin_attempts, _toxin_cached
        phase = [(800, True), (3100, False)]
        hits = list(toxin_attempts(phase, [1000, 3000], [900]))
        before = _toxin_cached.cache_info().hits
        replay = list(toxin_attempts(phase[:1], [1000, 3000, 5000], [900],
                                     {500: [.2], 1000: [.5], 4000: [.75]}, stop=4000))
        self.assertEqual(hits, [(1000, 1.), (3000, 1.)])
        self.assertEqual(replay, hits)
        self.assertEqual(_toxin_cached.cache_info().hits, before + 1)

    def test_shared_toxin_prefix_matches_a_fresh_run(self):
        from engine.common.poison import _toxin_cached, _previous, _CHECKPOINT
        prefix = ((0, 1, False),) + tuple((i, 0, .003) for i in range(1, _CHECKPOINT + 10))
        for tol in (1e-13, .01):
            for changed in (0, _CHECKPOINT - 1, _CHECKPOINT, len(prefix)):
                other = list(prefix + ((2500, 0, .5),))
                other[changed] = (other[changed][0], 0, .25)
                run = _toxin_cached.__wrapped__
                run(prefix, 1e-13)
                shared = run(tuple(other), tol)
                _previous.toxin = None
                self.assertEqual(shared, run(tuple(other), tol))

    def test_drain_prefix_preserves_ticks_and_cutoff(self):
        from engine.common.poison import _previous, _DRAIN_STEP
        events = tuple((i * 50, i % 9 == 0) for i in range(_DRAIN_STEP + 20))
        run = distribution.__wrapped__
        for end, tol in ((15000, 1e-13), (14000, 1e-13), (15000, .001)):
            for index in (_DRAIN_STEP - 1, _DRAIN_STEP, len(events)):
                run(events, 15000)
                changed = events[:index] + ((12000, False),)
                resumed = run(changed, end, tol)
                _previous.drain = None
                self.assertEqual(resumed, run(changed, end, tol))

    def test_drain_alternating_openings_match_fresh_replay(self):
        from engine.common.poison import _previous, _DRAIN_STEP
        run = distribution.__wrapped__
        prefix = tuple((i * 50, i % 7 == 0) for i in range(2 * _DRAIN_STEP))
        changed = prefix + ((10000, False), (10000, True))
        _previous.drain = None
        expected = run(changed, 15000)
        _previous.drain = None
        run(prefix, 15000)
        run(tuple((at + 1, seed) for at, seed in prefix), 15000)
        self.assertEqual(run(changed, 15000), expected)
        self.assertLessEqual(len(_previous.drain), 4)

    def test_toxin_alternating_phases_keep_longest_prefix(self):
        from engine.common.poison import _toxin_cached, _previous, _CHECKPOINT
        run = _toxin_cached.__wrapped__
        phase = tuple((i * 100, 1, False) for i in range(2 * _CHECKPOINT))
        other = phase[:_CHECKPOINT] + ((20000, 0, .7),)
        changed = phase + ((38400, 0, .5),)
        _previous.toxin = None
        expected = run(changed, 1e-13)
        run(phase, 1e-13)
        run(other, 1e-13)
        self.assertEqual(run(changed, 1e-13), expected)
        self.assertLessEqual(len(_previous.toxin), 3)

    def test_cap_and_cutoff(self):
        stacks, damage = distribution(((0, False),) * 6, 1000)
        self.assertAlmostEqual(stacks[-1][5], 7 / 64)
        self.assertEqual(damage, ())

    def test_eruption_fire_reservation_and_replacement(self):
        from engine.common.persistent import persistent_hits
        from types import SimpleNamespace
        key = "POISON_MIST_DOT"
        model = SimpleNamespace(periodic_counts=[key], unlocked=lambda k: k == "MIST_ERUPTION",
                                skills={key: dict(icd=.4, window=20)})
        def hits(split, starts, end=42000):
            return persistent_hits(model, {key: dict(id=53020)}, {53020: starts}, split, end)["MIST_ERUPTION"]
        self.assertEqual(hits(19000, [0]), [20300])
        self.assertEqual(hits(20000, [0]), [])
        self.assertEqual(hits(0, [0], 20300), [])
        self.assertEqual(hits(0, [0, 19000]), [39300])

    def test_early_unlocks(self):
        for key, level in fp_mage._Model.EARLY_UNLOCK.items():
            for delta in (-1, 0):
                m = fp_mage._Model(dict(fp_mage.defaults("Chapter Boss"), level=level + delta,
                                        timeline_mode="Buffs first"))
                self.assertEqual(m.unlocked(key), delta == 0)
                if delta:
                    self.assertEqual(m.event_rows[key], (0, 0))

    def test_reset_refresh_mastery_and_target_change(self):
        from types import SimpleNamespace
        from engine.common.poison import ElementalReset
        for level, chance in ((71, 0), (72, .25), (81, .25), (82, .5)):
            r = ElementalReset(SimpleNamespace(level=level, ed_pct=12), [100, 200, 8000], 8000)
            self.assertEqual(r.value(100), 0)
            self.assertEqual(r.value(201), 12 * (1 - (1 - chance) ** 2))
            self.assertEqual(r.value(7100), 12 * chance)
            self.assertEqual(r.value(8000), 0)
            self.assertEqual(r.value(8001), 12 * chance)
            self.assertEqual(r.value(15000), 0)

    def test_boss_starts_clean(self):
        m = fp_mage._Model(dict(fp_mage.defaults("Breakthrough"), chapter_stage="39-2",
                                timeline_mode="Buffs first", level=200))
        clock = Poison(m, {52030:[100], 53020:[], 53030:[]}, {}, 19000, 36500)
        self.assertGreater(clock.factor(101), clock.factor(100))
        self.assertEqual(clock.factor(19000), clock.factor(100))
        self.assertEqual(clock.counts["boss"], 0)
        self.assertEqual(clock.counts["normal"], 9)
        self.assertGreater(m.event_info["expected_procs"]["ELEMENTAL_DRAIN"]["boss"], 0)
        self.assertNotIn("ELEMENTAL_DRAIN", m.event_info["expected_rows"])


if __name__ == "__main__":
    unittest.main()
