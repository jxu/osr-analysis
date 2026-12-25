import argparse
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import collect


class TestCollect(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.inventory = self.root / "replays.csv"
        self.header = Path("replays.csv").read_bytes().splitlines(keepends=True)[0]
        self.inventory.write_bytes(self.header)
        self.sid = "8143737514"
        self.data = Path("replays/solo-replay-osu_713935_8143737514.osr").read_bytes()
        self.map_data = Path("maps/713935.osu").read_bytes()
        self.score = dict(id=int(self.sid), ruleset_id=0, beatmap_id=713935, pp=113.514)
        self.beatmap = dict(id=713935, version="Light Insane", difficulty_rating=4.22224,
                            beatmapset_id=320118, beatmapset={"title": "No title"})
        self.auth = self.enter_patch("collect.authenticate", return_value={"Authorization": "test"})
        self.get = self.enter_patch("collect.get")

    def enter_patch(self, name, **kwargs):
        mock = patch(name, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def test_score_url(self):
        self.assertEqual(collect.score_id("https://osu.ppy.sh/scores/8143737514?x=1"), self.sid)
        with self.assertRaises(argparse.ArgumentTypeError):
            collect.score_id("https://osu.ppy.sh/beatmaps/713935")

    def test_collect_then_verify_and_annotate_offline(self):
        self.get.side_effect = [self.score, self.data, self.beatmap, self.map_data]
        status, row = collect.collect(self.sid, {}, self.root)
        self.assertEqual(status, "Added")
        self.assertEqual((row["star_rating"], row["pp"], row["mods"]), ("4.22", "114", "NM"))
        self.assertEqual(row["label_classification"], "")
        self.assertEqual((self.root / row["local_map_path"]).read_bytes(), self.map_data)
        self.auth.reset_mock()
        self.get.reset_mock()
        labels = dict(label_classification="suspected_cheating", suspected_cheat_type="relax")
        self.assertEqual(collect.collect(self.sid, labels, self.root)[0], "Updated")
        before = self.inventory.read_bytes()
        self.assertEqual(collect.collect(self.sid, {}, self.root)[0], "Verified")
        with self.assertRaisesRegex(ValueError, "differs"):
            collect.collect(self.sid, {"label_classification": "legitimate"}, self.root)
        (self.root / row["replay_path"]).write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            collect.collect(self.sid, {}, self.root)
        self.auth.assert_not_called()
        self.get.assert_not_called()
        self.assertEqual(before, self.inventory.read_bytes())
        with self.inventory.open(newline="") as f:
            saved, = csv.DictReader(f)
            self.assertEqual(saved["suspected_cheat_type"], "relax")

    def test_missing_score_reuses_map_by_checksum(self):
        maps = self.root / "maps"
        maps.mkdir()
        (maps / "existing.osu").write_bytes(self.map_data)
        self.get.side_effect = [{}, self.data, self.beatmap]
        _, row = collect.collect(self.sid, {}, self.root)
        self.assertIn("lookup?checksum=" + row["beatmap_md5"], self.get.call_args.args[0])
        self.assertEqual(row["local_map_path"], "maps/existing.osu")
        self.assertEqual((row["pp"], row["currently_restricted"]), ("", ""))
        self.assertIn("lookup unavailable", row["notes"])

    def test_reject_mismatches_before_saving(self):
        self.get.side_effect = [{}, self.data]
        with self.assertRaisesRegex(ValueError, "Embedded score ID"):
            collect.collect("999", {}, self.root)
        self.get.side_effect = [self.score, self.data, self.beatmap, b"wrong revision"]
        with self.assertRaisesRegex(ValueError, "MD5"):
            collect.collect(self.sid, {}, self.root)
        self.assertEqual(self.inventory.read_bytes(), self.header)
        self.assertEqual(list(self.root.iterdir()), [self.inventory])

    def test_stable_legacy_id_and_classic_mod(self):
        data = Path("replays/solo-replay-osu_550235_477196946.osr").read_bytes()
        score = dict(legacy_score_id=2322783833, mods=[{"acronym": "CL"}])
        replay, extra = collect.replay_info(data, "477196946", score)
        self.assertEqual(collect.mod_names(replay, extra, score), "NM")
        with self.assertRaisesRegex(ValueError, "Legacy score ID"):
            collect.replay_info(data, "477196946", dict(legacy_score_id=1))
