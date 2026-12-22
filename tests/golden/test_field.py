import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import factor_mode
FACTOR_MODE = factor_mode.pin("extended")
from engine.common.movement import Motion, estimate


def cast(skill, at):
    return SimpleNamespace(skill=skill, events=(at,))


class Field(unittest.TestCase):
    def test_facing_and_limits(self):
        f = Motion(5000, 0, 0, -1000, bounds=(-2000, 3000))
        g = f.with_casts([cast(163030, 100), cast(13030, 500)])
        self.assertEqual([g.player(t) for t in (0, 250, 400, 800)], [0, -1000, -2000, 1600])
        self.assertEqual(g.distance(250), 0)
        self.assertEqual(f.player(800), 0)
        self.assertFalse(f.with_casts([cast(51040, 10)]).moves)

    def test_map_wall(self):
        stage = SimpleNamespace(content_type="Breakthrough", chapter=20, stage=2)
        f = estimate(stage, [dict(id=134010, basic=True)], 20000, [], [])
        self.assertEqual(f.bounds, (-6799, 17549))
        self.assertEqual(f.with_casts([cast(72020, 0)]).player(500), -1000)


    def test_replacement(self):
        f = Motion(4000, 0, 0, 0, farming=True).populate([(0, 500, 2, 1000), (50, 100, 1, 0)])
        first = f.closest(0)
        self.assertEqual(f.closest(50).slot, 2)
        self.assertTrue(f.live(first, 50))
        g = f.remove(0, 10)
        self.assertEqual(g.closest(10).slot, 1)
        self.assertFalse(g.live(g.slots[0], 1010))
        self.assertEqual(sum(g.live(t, 1010) for t in g.slots), 2)
        g = g.remove(1, 20)
        self.assertEqual(sum(g.live(t, 1019) for t in g.slots), 1)
        self.assertEqual(sum(g.live(t, 1020) for t in g.slots), 3)
        self.assertEqual(g.remove(0, 1300).remove(1, 1400).slots[-1].born, 2400)

    def test_wall_and_pause(self):
        f = Motion(3000, 4000, 0, 0, waves=((0,1000,1000),),
                   bounds=(-1000,2000), pack_stops=((100,600,1),)).populate([(0,1000,3,0)])
        self.assertEqual(len(f.slots), 3)
        self.assertEqual(len(f.tracks), 1)
        self.assertTrue(f.closest(2499))
        self.assertIsNone(f.closest(2500))


    def test_reserved_target(self):
        from engine.common.impact import landed_time
        f = Motion(4000, 0, 0, 0, farming=True).populate([(0,500,1,100), (100,100,1,0)])
        self.assertEqual(landed_time("BRAIN_SCRAMBLER",124020,0,0,1000,f), 500)
        self.assertIsNone(landed_time("BRAIN_SCRAMBLER",124020,0,0,1000,f.remove(0,100)))
        self.assertEqual(landed_time("MAGIC_CRASH",14040,0,0,1000,f.remove(0,100)), 900)


    def test_retarget_preserves_flight(self):
        from engine.common.impact import cosmic_contact
        f = Motion(5000,0,0,0,farming=True).populate([(0,3000,1,0), (50,-1200,1,0)])
        self.assertEqual(cosmic_contact(f,0),250)
        self.assertEqual(cosmic_contact(f.remove(0,100),0),300)
        self.assertIsNone(cosmic_contact(f.remove(0,40),0))
        self.assertEqual(cosmic_contact(f.with_casts([]),0),250)


    def test_turn_at_boss_spawn_without_slots(self):
        from engine.common.impact import cosmic_contact
        # Travel 1200 mm right, then 3600 mm left to the new boss.
        stage = Motion(4500, 100, 2400, -2400)
        self.assertEqual(cosmic_contact(stage, 0), 400)
        waves = ((0, 2400, 0), (50, -100, 0))
        self.assertEqual(cosmic_contact(Motion(4500, 100, 0, -2400, waves=waves), 0), 400)
        self.assertIsNone(cosmic_contact(stage, 0, lifetime=400))
        # A contact before the switch remains on the original target.
        self.assertEqual(cosmic_contact(Motion(4500, 100, 600, -2400), 0), 50)

    def test_static_projectile_lifetime(self):
        from engine.common.impact import cosmic_contact
        stage = Motion(4500, 0, 0, 1200)
        self.assertIsNone(cosmic_contact(stage, 500, lifetime=100))
        self.assertEqual(cosmic_contact(stage, 500, lifetime=101), 600)

    def test_ground_contact(self):
        from engine.common.persistent import wall_ticks
        from engine.common.impact import landed_time
        f = Motion(5000,10000,0,0,waves=((0,1000,1000),(2000,1000,1000))).populate(
            [(0,1000,1,0),(2000,1000,1,0)])
        self.assertFalse(f.overlaps(1000,1000,500))
        self.assertTrue(f.overlaps(2000,1000,500))
        self.assertEqual(dict(wall_ticks([(0,1.)],3000,motion=f)), {2000:1.})
        self.assertIsNone(landed_time("FLAME_HAZE_BURST",54040,0,10000,3000,f))


    def test_covering_fire_moves_before_damage(self):
        from engine.common.timeline import player_actions, rotate
        for job, skill in (("bowmaster",72020), ("marksman",82020)):
            actions = tuple(a for a in player_actions(job, dict(level=100)) if a["id"] == skill)
            c = next(c for c in rotate(actions, 30000, 0) if c.skill == skill)
            self.assertEqual(c.move_at-c.start, 100)
            self.assertEqual(c.events[0]-c.start, 600)
            f = Motion(5000,0,0,3000,bounds=(-3000,5000)).with_casts([c])
            self.assertEqual(f.distance(c.events[0]),4000)


    def test_projectile_area_anchors(self):
        from engine.common.movement import in_area
        f = Motion(6000,10000,0,0,waves=((0,4000,1000),)).populate([(0,4000,1,0)])
        self.assertFalse(in_area(f,53020,0,1000))
        self.assertTrue(in_area(f,53020,0,2000))
        self.assertTrue(in_area(f,154020,0,500))
        self.assertTrue(in_area(f,154020,0,3000))  # exactly 3500 mm
        self.assertFalse(in_area(f,154020,0,3001))
        self.assertTrue(in_area(f,114090,0,1000))
        self.assertFalse(in_area(f,114090,0,4000))


    def test_turret_origin(self):
        f = Motion(6000,0,0,3000,bounds=(-2000,5000)).with_casts([cast(72020,100)])
        self.assertEqual(f.turret_contact(0,1000),1300)
        self.assertEqual(f.turret_contact(700,1000),1400)
        self.assertIsNone(Motion(6000,0,0,7001).turret_contact(0,1000))


    def test_stationary_turret_uses_its_own_range(self):
        from engine.common.persistent import persistent_hits
        key = "ARROW_PLATTER"
        clock = SimpleNamespace()
        model = SimpleNamespace(content=SimpleNamespace(timeline=clock),
                                periodic_counts={key: 1}, skills={key: dict(icd=.3, window=.3)})
        def contacts(gap):
            clock.motion = Motion(3000, 0, 0, gap)
            return persistent_hits(model, {key: {"id": 73040}}, {73040: [0]}, 0, 2000).get(key, [])
        self.assertEqual(contacts(7000), [1000])
        self.assertEqual(contacts(-4000), [700])
        self.assertEqual(contacts(7001), [])

    def test_horizontal_map_coverage(self):
        from engine.data.lanes import INDEX, LAYOUTS
        from engine.data.movement import RUSH, WAVES
        equipment = [LAYOUTS[v] for k,v in INDEX.items() if k[0] == 1002]
        self.assertEqual(len(equipment),160)
        self.assertTrue(all(limits is None for limits,_,_ in equipment))
        for stage, schedule in RUSH.items():
            limits, _, camps = LAYOUTS[INDEX[stage + (1,)]]
            speeds = {(t,x) for t,x,_ in WAVES[schedule]}
            self.assertTrue(all((t,x) in speeds for t,x,_,_ in camps))
            if limits:
                self.assertLessEqual(limits[0],0)
                self.assertGreaterEqual(limits[1],0)


if __name__ == "__main__":
    unittest.main()
