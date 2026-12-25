import unittest
from datetime import timedelta
from types import SimpleNamespace

from analyze import clean, history, measure, rank, np


class TestMovement(unittest.TestCase):
    def test_redundant_idle_sample_one_ms_early(self):
        def sample(ms, xy=(1, 2), down=False):
            return SimpleNamespace(offset=timedelta(milliseconds=ms), position=xy,
                                   key1=down, key2=False)

        t, _, _ = clean([sample(11562), sample(11561), sample(11565)])
        self.assertEqual(t.tolist(), [11562, 11565])
        for bad in (sample(11560), sample(11561, (2, 2)), sample(11561, down=True)):
            with self.assertRaises(ValueError):
                clean([sample(11562), bad])

    def test_duplicates_and_lead_in(self):
        frames = [SimpleNamespace(offset=timedelta(milliseconds=t), position=xy)
                  for t, xy in [(0, (256, -500)), (-7, (1, 1)), (1, (2, 3)), (1, (4, 5))]]
        t, xy, duplicates = clean(frames)
        self.assertEqual((t.tolist(), xy.tolist(), duplicates), ([1], [[4, 5]], 1))

    def test_constant_speed_across_cadences(self):
        for step in (16, 27):
            t = np.arange(0, 500, step)
            rows = list(measure(t, np.column_stack([t, t * 0])))
            for row in rows:
                self.assertEqual(row["speed"], 1000)
                self.assertAlmostEqual(row["max_deviation"], 0)
                self.assertEqual(row["stop"], 0)
            self.assertEqual(len([r for r in rank(rows, 5) if r["kind"] == "fast"]), 2)

    def test_turn_and_stop(self):
        t = np.arange(0, 151, 5)
        for x, kind in [(abs(t - 75), "reversal"), (np.minimum(t, 75), "stop")]:
            row = next(measure(t, np.column_stack([x, t * 0])))
            self.assertEqual(row[kind], 1000)


class TestHistory(unittest.TestCase):
    def test_deltas_use_adjacent_plays_by_same_player(self):
        rows = [dict(player=player, file=date, played_utc=date, hold_p50_ms=ms)
                for player, date, ms in [('A', '03', None), ('B', '01', 12), ('A', '02', 62),
                                         ('A', '01', 80), ('A', '04', 77)]]
        self.assertEqual([r['delta_hold_p50_ms'] for r in history(rows)],
                         [None, -18, None, None, None])
