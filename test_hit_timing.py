import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from slider import Replay

from analyze import load_replay
from hit_timing import Press, align, button_presses, circle_metrics, frames, load_map, timing


def frame(ms, first=False, second=False):
    return SimpleNamespace(offset=timedelta(milliseconds=ms), position=(20, 10),
                           key1=first, key2=second)


class TestTiming(unittest.TestCase):
    def test_overlapping_buttons_and_same_time_transitions(self):
        replay = SimpleNamespace(actions=[
            frame(100, True), frame(120, True, True), frame(130, False, True),
            frame(130, True, True), frame(160, True), frame(160 - 12345),
        ])
        presses = button_presses(frames(replay))
        self.assertEqual([(p.start, p.button, p.end) for p in presses],
                         [(100, 1, 130), (120, 2, 160), (130, 1, None)])

    def test_ambiguous_or_missing_press(self):
        objects = [SimpleNamespace(time=timedelta(milliseconds=t), position=(20, 10))
                   for t in (100, 180)]
        for clicks in ([], [140], [90, 110], [100, 100], [240]):
            presses = [Press(ms, 1, (20, 10)) for ms in clicks]
            hits = list(align(objects, presses, 32, 1))
            self.assertEqual(len(hits), 2)
            self.assertFalse(any('button' in h for h in hits))

    def test_slider_window_and_unfinished_hold(self):
        replay = Replay.from_path('replays/solo-replay-osu_713935_8143737514.osr',
                                  retrieve_beatmap=False)
        beatmap = load_map(Path('maps/713935.osu'), replay)
        slider = beatmap.hit_objects()[0]
        start = 2397
        end = start + 450
        for clicks in ([start], [start, start + 40], [start + 41], [start - 40]):
            presses = [Press(ms, 1, (20, 10), end + 1) for ms in clicks]
            hit, = align([slider], presses, 32, 1.5)
            self.assertEqual(hit['end_ms'], end)
            if clicks in ([start], [start - 40]):
                self.assertEqual(hit['release_error_ms'], 1)
                self.assertEqual(hit['hold_real_ms'], (end + 1 - clicks[0]) / 1.5)
            else:
                self.assertNotIn('release_error_ms', hit)
        hit, = align([slider], [Press(start, 1, (20, 10))], 32, 1)
        self.assertNotIn('release_error_ms', hit)

    def test_replay_regressions(self):
        for map_id, score, matched, close in [
            (713935, 8143737514, 162, 145), (5265850, 8138960058, 677, 1),
        ]:
            with self.subTest(score=score):
                replay = Replay.from_path(f'replays/solo-replay-osu_{map_id}_{score}.osr',
                                          retrieve_beatmap=False)
                beatmap = load_map(Path(f'maps/{map_id}.osu'), replay)
                summary, hits = timing(replay, beatmap)
                self.assertEqual(summary['releases_matched'], matched)
                self.assertEqual(summary['releases_0_1ms'], close)
                self.assertAlmostEqual(summary['releases_0_1ms_pct'], 100 * close / matched)
                if map_id == 713935:
                    self.assertAlmostEqual(summary['estimated_ur'], 101.9346, places=4)
                    self.assertEqual(summary['circles_edge'], 5)
                    self.assertEqual(len(hits), 260)
                    faster, _ = timing(replay, beatmap, rate=1.5)
                    self.assertAlmostEqual(faster['estimated_ur'], summary['estimated_ur'] / 1.5)
                    self.assertEqual(faster['releases_0_1ms'], close)


class TestCircleMetrics(unittest.TestCase):
    def test_medians_by_button_and_inclusive_boundary(self):
        hits = [dict(kind='circle', radius_fraction=1, button=b, hold_real_ms=ms)
                for b, ms in [(1, 68), (1, 70), (1, 72), (2, 90), (2, 90), (2, 93)]]
        excluded = [dict(kind='circle', radius_fraction=1.01, button=1, hold_real_ms=1),
                    dict(kind='circle', radius_fraction=0.5, button=1),
                    dict(kind='slider', radius_fraction=0.5, button=2, hold_real_ms=300)]
        metrics = circle_metrics(hits + excluded)
        self.assertEqual(metrics['button1_median_hold_ms'], 70)
        self.assertEqual(metrics['button2_median_hold_ms'], 90)
        self.assertEqual(metrics['circle_holds'], 6)
        self.assertEqual(metrics['holds_within_2ms'], 5)
        self.assertAlmostEqual(metrics['holds_within_2ms_pct'], 500 / 6)
        self.assertTrue(all('hold_within_2ms' not in h for h in excluded))
        self.assertIsNone(metrics['late_entries_pct'])
        self.assertIsNone(circle_metrics([])['holds_within_2ms_pct'])

    def test_previous_distinct_sample_and_late_boundary(self):
        obj = SimpleNamespace(time=timedelta(milliseconds=100), position=(20, 10))
        for ms, x, expected in [(118, 31, None), (119, 30, 0), (119, 31, 1)]:
            prev = frame(110)
            prev.position = (x, 10)
            actions = [frame(110), prev, frame(ms), frame(ms, True), frame(150)]
            hit, = align([obj], button_presses(actions), 10, 1.2)
            self.assertEqual(hit.get('late_entry'), expected)
            self.assertAlmostEqual(hit['previous_gap_real_ms'], (ms - 110) / 1.2)
        no_previous, = align([obj], [Press(120, 1, (20, 10), 151)], 10, 1)
        self.assertNotIn('late_entry', no_previous)

    def test_reported_plays_and_custom_nightcore(self):
        for bid, sid, holds, close, late, entries in [
            (4691635, 7960181807, 511, 463, 77, 22),
            (5450973, 8138921290, 390, 366, 50, 8),
            (1861487, 8138836638, 1669, 1643, 126, 44),
        ]:
            with self.subTest(score=sid):
                path = Path(f'replays/solo-replay-osu_{bid}_{sid}.osr')
                replay, rate = load_replay(path)
                metrics, hits = timing(replay, load_map(Path(f'maps/{bid}.osu'), replay), rate)
                self.assertEqual(metrics['circle_holds'], holds)
                self.assertEqual(metrics['holds_within_2ms'], close)
                self.assertEqual(metrics['late_circles'], late)
                self.assertEqual(metrics['late_entries'], entries)
                self.assertAlmostEqual(metrics['late_entries_pct'], 100 * entries / late)
                self.assertEqual(sum(h.get('late_entry', 0) for h in hits), entries)
                if bid == 5450973:
                    self.assertEqual(rate, 1.2)
                    self.assertAlmostEqual(metrics['estimated_ur'], 110.37, places=2)
                    self.assertEqual(load_replay(path, 1.5)[1], 1.5)
