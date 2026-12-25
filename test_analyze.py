import unittest
from datetime import timedelta
from types import SimpleNamespace

from analyze import centering, clean, history, measure, rank, np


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


class TestCentering(unittest.TestCase):
    def test_matched_denominator_and_adjacent_samples(self):
        t = np.array([0, 10, 20, 70, 80])
        xy = np.array([[1, 0], [4, 0], [6, 0], [7, 0], [9, 0]])
        def hit(ms, dx, duplicate=False):
            return dict(kind='circle', pattern='stream', start_ms=ms, press_error_ms=0,
                        button=1, dx=dx, dy=0, duplicate_press_ms=duplicate)

        hits = [hit(10, 1), hit(20, 4, True), hit(70, 11), dict(kind='circle')]
        circle, slider, stream, jump = centering(hits, t, xy, 10, 2)
        self.assertEqual((circle['targets'], circle['matched'], stream['matched']), (4, 3, 3))
        self.assertEqual((circle['within_1_unit'], circle['within_40pct_radius']), (1, 2))
        self.assertEqual(circle['p50_radius'], .4)
        self.assertGreater(circle['p95_radius'], 1)
        self.assertEqual(circle['triples'], 1)
        self.assertEqual(circle['median_before_gap_real_ms'], 5)
        self.assertEqual([circle[f'median_{k}_units'] for k in ('before', 'press', 'after')], [2, 1, 3])
        self.assertIsNone(slider['p50_units'])
        self.assertIsNone(jump['median_press_units'])
