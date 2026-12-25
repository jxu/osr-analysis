import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from slider import Replay

from hit_timing import Press, align, button_presses, frames, load_map, timing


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
