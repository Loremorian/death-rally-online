import random
import unittest

from drmp.settings import LIMITS, RIVALS, UPGRADES, draw_random_grid, validate


class ArcadeRandomTests(unittest.TestCase):
    def test_draws_all_standard_models_and_equipment_within_limits(self):
        cfg = validate(dict(track=10, laps=1, car=6, bot_car=6, engine=0, tire=0,
                            armour=0, random_grid=1, mines=1, spikes=1, unlimited_mines=1))
        rng = random.Random(3701)
        tracks = set()
        models, combos, levels = set(), set(), set()
        for count in (1, 2, 3, 4):
            for _ in range(200):
                names = [dict(name=f"PLAYER{i}") for i in range(count)]
                match, rivals, slots = draw_random_grid(cfg, names, rng)
                self.assertEqual((match["mines"], match["spikes"], match["unlimited_mines"]), (0, 0, 0))
                tracks.add(match["track"])
                self.assertEqual(len(slots), 4)
                self.assertEqual(len(set(rivals)), 4-count)
                self.assertTrue(all(0 <= rival < len(RIVALS) for rival in rivals))
                host_model = slots[0]["loadout"]["car"]
                self.assertEqual(host_model, match["car"])
                for i, s in enumerate(slots):
                    d = s["loadout"]
                    model = d["car"]
                    self.assertIn(model, range(6))
                    self.assertLessEqual(abs(model - host_model), 1)
                    if i >= count:
                        self.assertEqual(model, match["bot_cars"][i-count])
                    models.add(model)
                    combos.add(tuple(s["supplies"]))
                    for part, cap in zip(UPGRADES,LIMITS[model]):
                        self.assertIn(d[part],range(cap+1))
                        if i >= count:
                            levels.add((model,part,d[part]))
        self.assertEqual(models, set(range(6)))
        self.assertEqual(combos, {(), ("mines",), ("spikes",), ("mines","spikes")})
        self.assertEqual(levels, {(m,k,v) for m in range(6) for k,c in zip(UPGRADES,LIMITS[m]) for v in range(c+1)})
        self.assertEqual(tracks, set(range(1,11)))
        self.assertEqual(cfg["track"],10)
        self.assertEqual(cfg["car"],6)
