import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from switch import demo, resolve_plate, plate, PRESETS


class PresetTests(unittest.TestCase):
    def test_schedule(self):
        self.assertEqual(demo(["10", "4"], "2.5"),
                         [["0", "builtin:10"], ["5/2", "builtin:04"]])
        self.assertEqual(len(demo([], "3")), 6)
        with self.assertRaises(SystemExit):
            demo(["03"], "3")

    def test_assets_and_lights(self):
        for number in PRESETS:
            key = "builtin:" + number
            path, profile = resolve_plate({}, Path.cwd(), key, (1920, 1080))
            self.assertEqual(plate(path, (320, 180)).shape, (180, 320, 3))
            self.assertTrue(profile["sources"])
            self.assertEqual(resolve_plate({}, Path.cwd(), key, (720, 1280))[1], {})
