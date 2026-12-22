"""Regression checks for supplementary events surviving normal map updates."""

import json
import re
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/updater"))
import core
import map_events
from map_background import load_background


class MapEventsTests(unittest.TestCase):
    def test_merge_preserves_native_and_replaces_existing_supplement(self):
        native = [["BARN_1", "BARN", 11, 22, 33]]
        events = {"points": [{"id":"EVENT_1", "category":"ROAD", "x":44, "z":55}]}
        first = map_events.merge_poi(native, events)
        second = map_events.merge_poi(first, events)
        self.assertEqual(second, first)
        self.assertEqual(native, [["BARN_1", "BARN", 11, 22, 33]])
        self.assertEqual(first[1], ["EVENT_1", "ROAD", 44, None, 55])
        events["points"][0]["x"] = 66
        self.assertEqual(map_events.merge_poi(first, events)[1][2], 66)

    def test_every_event_has_three_official_names_and_an_available_icon(self):
        events = map_events.load_events()
        self.assertEqual(len(events["points"]), 245)
        self.assertEqual(len({p["id"] for p in events["points"]}), 245)
        for p in events["points"]:
            self.assertTrue(all(p["names"].get(lang) for lang in ["zh", "tw", "en"]), p["id"])
            self.assertTrue(p["locale_key"].startswith("IDS_"))
            self.assertTrue(p["locale_table"])
            icon = p.get("icon", events["categories"][p["category"]]["icon"])
            self.assertTrue((ROOT / "output/assets/map-icons" / (icon+".png")).is_file(), icon)

    def test_recalibrated_categories_have_one_source_marker_per_location(self):
        events = map_events.load_events()
        counts = Counter(p["category"] for p in events["points"])
        expected = {"SPEEDCAM":30, "SPEEDZONE":30, "DRIFT":20,
                    "DANGER_SIGN":20, "TRAIL":11, "TRAIL_FINISH":11,
                    "TIME_ATTACK":4, "FESTIVAL_SITE":2, "PLAYER_HOUSE":8}
        self.assertEqual({k:counts[k] for k in expected}, expected)
        self.assertNotIn("ESTATE", counts)

    def test_trailblazer_gates_are_distinct_and_share_the_official_name(self):
        points = map_events.load_events()["points"]
        starts = {p["locale_key"]:p for p in points if p["category"] == "TRAIL"}
        finishes = {p["locale_key"]:p for p in points if p["category"] == "TRAIL_FINISH"}
        self.assertEqual(set(starts), set(finishes))
        for key, start in starts.items():
            finish = finishes[key]
            self.assertNotEqual(start["id"], finish["id"])
            self.assertEqual(start["names"], finish["names"])
            self.assertNotEqual((start["x"], start["z"]), (finish["x"], finish["z"]))

    def test_replacements_remove_legacy_endpoints_and_duplicate_festival_markers(self):
        native = [["BARN_1", "BARN", 1, 2, 3], ["SPEEDCAMERA_1_LEFT", "SPEEDCAM", 4, 5, 6],
                  ["ESTATE_ENTRANCE_1", "ESTATE", 7, 8, 9], ["OLD_FESTIVAL", "LANDMARK", 10, 11, 12]]
        events = {"replace_native_categories":["SPEEDCAM", "ESTATE"],
                  "replace_native_ids":["OLD_FESTIVAL"],
                  "points":[{"id":"EVENT_CAMERA", "category":"SPEEDCAM", "x":13, "z":14}]}
        merged = map_events.merge_poi(native, events)
        self.assertEqual([p[0] for p in merged], ["BARN_1", "EVENT_CAMERA"])
        self.assertEqual(map_events.merge_poi(merged, events), merged)

    def test_source_sync_keeps_events_and_handles_unknown_altitude_on_repeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            src, out = folder / "upstream", folder / "output"
            src.mkdir()
            out.mkdir()
            (src / "fh6_map.html").write_text("<html>old upstream template</html>")
            (src / "poi.json").write_text(json.dumps([["BARN_1", "BARN", 11, 22, 33],
                ["SPEEDCAMERA_1_LEFT", "SPEEDCAM", 1, 2, 3], ["ESTATE_1", "ESTATE", 4, 5, 6]]))
            poi_path = folder / "map_poi.json"
            with patch.object(core, "OUT", out), patch.object(core, "MAP_POI", poi_path):
                first = core.sync_map(src, log=lambda _: None)
                second = core.sync_map(src, log=lambda _: None)
            self.assertEqual(first["total"], 246)
            self.assertEqual(second["added"], [])
            self.assertEqual(second["removed"], [])
            self.assertEqual(second["moved"], [])
            data = json.loads(poi_path.read_text(encoding="utf-8"))
            self.assertTrue(all(p[3] is None for p in data if p[0].startswith("EVENT_")))
            html = (out / "map.html").read_text(encoding="utf-8")
            self.assertIn("ForzaGarage", html)
            self.assertIn("const EVENT_CATEGORIES =", html)
            self.assertIn("const ROAD_DATA =", html)
            expected_roads = json.loads((ROOT / "data/map_roads.json").read_text(encoding="utf-8"))["roads"]
            embedded_roads = json.loads(re.search(r"const ROAD_DATA = (.*?);\n", html).group(1))["roads"]
            self.assertEqual(embedded_roads, expected_roads)
            self.assertIn("来源未提供高度", html)
            self.assertNotRegex(html, r"__(?:MAP|EVENT)_[A-Z_]+__")
            self.assertEqual(len(re.findall(r"<script\b", html)), html.count("</script>"))

    def test_point_updates_preserve_the_installed_native_map(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            src, out = folder / "upstream", folder / "output"
            src.mkdir()
            maps = out / "map"
            maps.mkdir(parents=True)
            (src / "fh6_map.html").write_text("<html>old upstream template</html>")
            (src / "poi.json").write_text(json.dumps([["BARN_1", "BARN", 11, 22, 33]]))
            Image.new("RGB", (8, 8), "red").save(src / "fh6_map_summer_4096.jpg")
            Image.new("RGB", (8, 8), "green").save(maps / "native-overview.webp")
            (maps / "0-0-0.webp").write_bytes(b"retained native tile")
            assets = {"schema":1, "image":"native-overview.webp", "width":8192, "height":8192,
                      "season":"Summer", "tiles":{"maxLevel":0,"size":1024,"gutter":1,
                                                   "url":"{level}-{row}-{col}.webp"}}
            (maps / "background.json").write_text(json.dumps(assets))
            before = {p.name:p.read_bytes() for p in maps.iterdir()}
            with patch.object(core, "OUT", out), patch.object(core, "MAP_POI", folder / "poi.json"):
                first = core.sync_map(src, log=lambda _: None)
                second = core.sync_map(src, log=lambda _: None)
            self.assertEqual(first["img"], "native-overview.webp")
            self.assertEqual(second["img"], first["img"])
            self.assertEqual(before, {p.name:p.read_bytes() for p in maps.iterdir()})
            html = (out / "map.html").read_text(encoding="utf-8")
            self.assertIn('BG.src = "map/native-overview.webp"', html)
            self.assertIn('"width":8192', html)
            self.assertEqual(load_background(maps), assets)
            (maps / "0-0-0.webp").unlink()
            with self.assertRaisesRegex(ValueError, "tile is missing"):
                load_background(maps)

    def test_official_image_updates_keep_rectangular_bounds_and_codec_fallback(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            src, out = folder / "upstream", folder / "output"
            src.mkdir()
            maps = out / "map"
            maps.mkdir(parents=True)
            (src / "fh6_map.html").write_text("<html>old square map</html>")
            (src / "poi.json").write_text(json.dumps([["BARN_1", "BARN", 11, 22, 33]]))
            Image.new("RGB", (8, 8), "green").save(maps / "official.webp")
            (maps / "0-0-0.avif").write_bytes(b"avif retained")
            (maps / "0-0-0.webp").write_bytes(b"webp retained")
            assets = {"schema":2,"image":"official.webp","label":"官方道路地图","roadsBaked":True,
                      "width":4320,"height":5400,"bounds":{"x":694,"y":131,"width":3054,"height":3817.5},
                      "tiles":{"maxLevel":0,"size":512,"gutter":8,"levels":[{"width":270,"height":338,"rows":1,"columns":1}],
                               "url":"{level}-{row}-{col}.avif","fallbackUrl":"{level}-{row}-{col}.webp"}}
            (maps / "background.json").write_text(json.dumps(assets), encoding="utf-8")
            before = {p.name:p.read_bytes() for p in maps.iterdir()}
            with patch.object(core, "OUT", out), patch.object(core, "MAP_POI", folder / "poi.json"):
                first = core.sync_map(src, log=lambda _: None)
                second = core.sync_map(src, log=lambda _: None)
            self.assertEqual(first["img"], "official.webp")
            self.assertEqual(second["img"], first["img"])
            self.assertEqual(before, {p.name:p.read_bytes() for p in maps.iterdir()})
            html = (out / "map.html").read_text(encoding="utf-8")
            background = json.loads(re.search(r"const MAP_BACKGROUND = (.*?);\n", html).group(1))
            roads = json.loads(re.search(r"const ROAD_DATA = (.*?);\n", html).group(1))
            self.assertEqual(background["bounds"], assets["bounds"])
            self.assertEqual(roads["roads"], [])
            self.assertEqual(background["tiles"]["fallbackUrl"], assets["tiles"]["fallbackUrl"])
            self.assertIn("const MAP = { size:22035, ox:-12548, oz:-11281, px:4096 };", html)
            (maps / "0-0-0.webp").unlink()
            with self.assertRaisesRegex(ValueError, "tile is missing"):
                load_background(maps)


if __name__ == "__main__":
    unittest.main()
